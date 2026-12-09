"""yt-dlp extractor plugin for eporner.com.

Eporner watch pages embed a 32-character hexadecimal ``hash`` that must be
transformed before the player API will return the source list:

    https://www.eporner.com/xhr/video/<id>?hash=<derived>&device=generic

Each eight-character chunk of the hash is read as a big-endian integer and
written in base 36. The resulting string unlocks the JSON document containing
the direct MP4 qualities (and an HLS manifest when present).

This plugin accepts the modern ``/video-<id>/<slug>/`` layout, the legacy
``/hd-porn/<id>/<slug>/`` layout and ``/embed/<id>`` embeds.
"""

from __future__ import annotations

import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    encode_base_n,
    get_elements_by_class,
    int_or_none,
    join_nonempty,
    merge_dicts,
    parse_duration,
    str_to_int,
    url_or_none,
)

__all__ = ["EpornerIE"]

_HASH_RE = re.compile(r'hash\s*[:=]\s*["\']([\da-f]{32})', re.I)
_HEIGHT_RE = re.compile(r"(\d+)[pP]")
_FPS_RE = re.compile(r"(\d+)fps", re.I)
_VIEWS_RE = re.compile(
    r'id=["\']cinemaviews1["\'][^>]*>\s*([0-9,]+)')


def _find_hash(webpage):
    """Return the 32-character player hash embedded in a watch page."""
    match = _HASH_RE.search(webpage or "")
    return match.group(1) if match else None


def _calc_hash(vid_hash):
    """Derive the player API hash from the page hash.

    ``vid_hash`` is 32 hex characters. Every eight-character block is parsed
    as a big-endian integer and re-encoded in base 36, giving a 20-character
    token such as ``1f2g3h4i5j6k7l8m9n0o``.
    """
    if not vid_hash or len(vid_hash) < 32:
        raise ValueError("expected a 32-character hash")
    return "".join(
        encode_base_n(int(vid_hash[offset:offset + 8], 16), 36)
        for offset in range(0, 32, 8)
    )


def _format_metadata(format_id):
    """Extract ``(height, fps)`` from an Eporner format id.

    Ids look like ``720p``, ``1080p60fps`` or ``av1-2160p``.
    """
    text = str(format_id or "")
    height_match = _HEIGHT_RE.search(text)
    fps_match = _FPS_RE.search(text)
    return (
        int_or_none(height_match.group(1)) if height_match else None,
        int_or_none(fps_match.group(1)) if fps_match else None,
    )


def _source_formats(sources):
    """Flatten Eporner's ``sources`` mapping into ``(kind, id, src)`` rows.

    The API groups formats by protocol (``mp4``, ``hls``, ...); unknown or
    malformed entries are skipped.
    """
    rows = []
    if not isinstance(sources, dict):
        return rows
    for kind, formats_dict in sources.items():
        if not isinstance(formats_dict, dict):
            continue
        for format_id, format_dict in formats_dict.items():
            if not isinstance(format_dict, dict):
                continue
            src = url_or_none(format_dict.get("src"))
            if not src or not src.startswith("http"):
                continue
            rows.append((str(kind), str(format_id), src))
    return rows


class EpornerIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?eporner\.com/"
        r"(?:(?:hd-porn|embed)/|video-)(?P<id>\w+)"
        r"(?:/(?P<display_id>[\w-]+))?"
    )
    _TESTS = [
        {
            "url": "https://www.eporner.com/video-FJsA19J3Y3H/one-of-the-greats/",
            "only_matching": True,
        },
        {
            "url": "https://www.eporner.com/hd-porn/3YRUtzMcWn0/Star-Wars-XXX-Parody/",
            "only_matching": True,
        },
        {
            "url": "https://www.eporner.com/hd-porn/3YRUtzMcWn0",
            "only_matching": True,
        },
        {
            "url": "https://www.eporner.com/embed/3YRUtzMcWn0",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group("id")
        display_id = mobj.group("display_id") or video_id

        webpage, urlh = self._download_webpage_handle(url, display_id)
        # The embed and legacy forms redirect to the canonical watch page.
        video_id = self._match_id(urlh.url)

        vid_hash = _find_hash(webpage)
        if not vid_hash:
            raise ExtractorError(
                "Unable to extract the player hash", expected=True)

        title = self._og_search_title(webpage, default=None) or (
            self._html_search_regex(
                r"<title>(.+?) - EPORNER", webpage, "title"))

        video = self._download_json(
            f"https://www.eporner.com/xhr/video/{video_id}",
            display_id,
            note="Downloading video JSON",
            query={
                "hash": _calc_hash(vid_hash),
                "device": "generic",
                "domain": "www.eporner.com",
                "fallback": "false",
            },
        )

        if video.get("available") is False:
            raise ExtractorError(
                f"{self.IE_NAME} said: {video.get('message')}", expected=True)

        has_av1 = bool(get_elements_by_class("download-av1", webpage))
        formats = []
        for kind, format_id, src in _source_formats(video.get("sources")):
            if kind == "hls":
                formats.extend(self._extract_m3u8_formats(
                    src, display_id, "mp4", entry_protocol="m3u8_native",
                    m3u8_id=kind, fatal=False))
                continue

            height, fps = _format_metadata(format_id)
            formats.append({
                "url": src,
                "format_id": format_id,
                "height": height,
                "fps": fps,
            })
            if has_av1:
                formats.append({
                    "url": src.replace(".mp4", "-av1.mp4"),
                    "format_id": join_nonempty("av1", format_id),
                    "height": height,
                    "fps": fps,
                    "vcodec": "av1",
                })

        json_ld = self._search_json_ld(webpage, display_id, default={})

        duration = parse_duration(
            self._html_search_meta("duration", webpage, default=None))
        view_match = _VIEWS_RE.search(webpage)
        view_count = str_to_int(view_match.group(1)) if view_match else None

        return merge_dicts(json_ld, {
            "id": video_id,
            "display_id": display_id,
            "title": title,
            "duration": duration,
            "view_count": view_count,
            "formats": formats,
            "age_limit": 18,
        })

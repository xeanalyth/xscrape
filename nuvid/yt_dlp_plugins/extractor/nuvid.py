"""yt-dlp extractor plugin for nuvid.com.

Nuvid's player configuration is public JSON:

    /player_config_json/?vid=<id>&aid=0&domain_id=0&embed=0&check_speed=0

It carries the title, duration, poster and direct MP4 qualities. This plugin
accepts both the desktop and mobile video URLs and exposes every available
quality (360p, 720p and 4k when present).
"""

from __future__ import annotations

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    int_or_none,
    parse_duration,
    strip_or_none,
    url_or_none,
)

__all__ = ["NuvidIE"]

_QUALITIES = {
    "lq": ("360p", 360),
    "hq": ("720p", 720),
    "4k": ("2160p", 2160),
}


class NuvidIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www|m)\.nuvid\.com/video/(?P<id>[0-9]+)"
    )
    _TESTS = [
        {
            "url": "https://www.nuvid.com/video/6513023/italian-babe",
            "info_dict": {
                "id": "6513023",
                "ext": "mp4",
                "title": "italian babe",
                "duration": 321,
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://m.nuvid.com/video/6523263",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        config = self._download_json(
            "https://www.nuvid.com/player_config_json/",
            video_id, note="Downloading player configuration",
            query={
                "vid": video_id,
                "aid": 0,
                "domain_id": 0,
                "embed": 0,
                "check_speed": 0,
            },
            headers={
                "Accept": "application/json, text/javascript, */*; q=0.01",
                "Content-Type": (
                    "application/x-www-form-urlencoded; charset=utf-8"
                ),
                "Referer": url,
            },
        )

        formats = []
        files = config.get("files") if isinstance(config, dict) else None
        if isinstance(files, dict):
            for quality, source in files.items():
                if not source:
                    continue
                label, height = _QUALITIES.get(
                    str(quality).casefold(),
                    (str(quality), int_or_none(str(quality).rstrip("p"))),
                )
                formats.append({
                    "url": source,
                    "format_id": label,
                    "height": height,
                    "ext": "mp4",
                    "http_headers": {"Referer": url},
                })
        self._check_formats(formats, video_id)
        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True)

        title = strip_or_none(config.get("title"))
        if not title:
            raise ExtractorError(
                "Unable to extract video title", expected=True)

        thumbnail = url_or_none(config.get("poster"))
        thumbnails = []
        thumbs = config.get("thumbs")
        if isinstance(thumbs, dict):
            base = thumbs.get("url")
            extension = thumbs.get("extension") or ".jpg"
            try:
                quantity = int(thumbs.get("qty") or 0)
            except (TypeError, ValueError):
                quantity = 0
            if url_or_none(base) and quantity:
                for index in range(1, quantity + 1):
                    thumbnails.append({
                        "url": f"{base}{index}{extension}",
                        "id": f"frame-{index}",
                    })
        if thumbnail:
            thumbnails.insert(0, {"url": thumbnail, "preference": 1})

        return {
            "id": video_id,
            "title": title,
            "formats": formats,
            "thumbnails": thumbnails or None,
            "duration": (
                parse_duration(config.get("duration"))
                or parse_duration(config.get("duration_format"))
            ),
            "age_limit": 18,
            "webpage_url": url,
        }

"""yt-dlp extractor for Qorno scene links.

Qorno does not host video files.  A scene link is always a tracking redirect::

    https://www.qorno.com/out/?l=<base64 payload>

The base64 payload contains the partner page URL as a length-prefixed UTF-8
string.  This extractor decodes that URL and returns a ``url_result`` so
yt-dlp can hand the partner page to its own extractors (or the generic
extractor).  It deliberately does not guess media URLs or download anything.
"""

from __future__ import annotations

import base64
import html
import re
import urllib.parse
from typing import Optional

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, parse_duration, url_or_none

__all__ = ["QornoIE", "AroundXxxIE"]


def decode_out_target(url: str) -> Optional[str]:
    """Return the partner URL encoded in a Qorno ``/out/`` link."""
    text = html.unescape(str(url or "").strip())
    parsed = urllib.parse.urlsplit(text)
    if parsed.path.rstrip("/") != "/out":
        return None
    encoded = (urllib.parse.parse_qs(parsed.query).get("l") or [""])[0]
    if not encoded:
        return None
    encoded = urllib.parse.unquote(encoded)
    padded = encoded + "=" * (-len(encoded) % 4)
    try:
        payload = base64.b64decode(padded, validate=False)
    except (ValueError, TypeError):
        return None
    match = re.search(rb"https?://[\x21-\x7e]+", payload)
    if not match:
        return None
    return match.group(0).decode("utf-8", "replace").rstrip(".,;")


class QornoIE(InfoExtractor):
    IE_NAME = "qorno"
    IE_DESC = "Qorno scene redirects (delegates to the partner extractor)"
    _VALID_URL = (
        r"https?://(?:www\.)?qorno\.com/out/"
        r"(?:\?[^#]*?\bl=(?P<id>[^&#]+)[^#]*)"
    )

    _TESTS = [
        {
            "url": (
                "https://www.qorno.com/out/?l=3AASPM4iDZS9q0lnQ045MUgwb1Jh"
                "AtlFaHR0cHM6Ly9hcm91bmQueHh4L3ZpZGVvcy8xMTU2NDgyL2JyYW5kaS1s"
                "b3ZlLWludGVycmFjaWFsLXBvcm4vP2FmZj0xMA%3D%3D"
            ),
            "info_dict": {
                "_type": "url",
                "url": (
                    "https://around.xxx/videos/1156482/"
                    "brandi-love-interracial-porn?aff=10"
                ),
            },
            "skip": "Redirect-only extractor; no media is hosted on Qorno.",
        }
    ]

    def _real_extract(self, url):
        target = decode_out_target(url)
        if not target:
            raise ExtractorError(
                "Could not decode the Qorno /out/ redirect payload",
                expected=True,
            )
        self.to_screen(f"Qorno redirects to {target}")
        return self.url_result(target)


class AroundXxxIE(InfoExtractor):
    """Extract Around.xxx partner pages used by Qorno redirects."""

    IE_NAME = "around.xxx"
    _VALID_URL = (
        r"https?://(?:www\.)?around\.xxx/(?:videos?|embed)/(?P<id>\d+)"
    )
    _TESTS = [{
        "url": (
            "https://around.xxx/videos/1156482/"
            "brandi-love-interracial-porn?aff=10"
        ),
        "info_dict": {
            "id": "1156482",
            "ext": "mp4",
            "title": "Brandi Love interracial porn",
            "age_limit": 18,
        },
        "params": {"skip_download": True},
    }]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id).replace("\\/", "/")

        title = (
            self._html_search_meta(
                ["og:title", "twitter:title"], webpage, default=None)
            or self._html_search_regex(
                r"<title[^>]*>([^<]+)", webpage, "title", default=None)
            or f"Around.xxx video {video_id}"
        )
        title = html.unescape(title).split("|", 1)[0].strip()

        description = self._html_search_meta(
            ["og:description", "twitter:description"], webpage, default=None)
        thumbnail = url_or_none(self._html_search_meta(
            ["og:image", "twitter:image"], webpage, default=None))

        duration = None
        match = re.search(
            r'"duration"\s*:\s*"([^"]+)"', webpage, re.IGNORECASE)
        if match:
            duration = parse_duration(match.group(1))

        formats = []
        seen = set()
        for media_url in re.findall(
                r'https?://kvs\.around\.xxx/get_file/[^"\'\s<>\\]+\.mp4'
                r'[^"\'\s<>\\]*', webpage):
            media_url = html.unescape(media_url).rstrip("\\")
            if media_url in seen:
                continue
            seen.add(media_url)
            height = None
            quality = re.search(r"_(\d{3,4})p", media_url)
            if quality:
                height = int(quality.group(1))
            formats.append({
                "url": media_url,
                "format_id": f"{height}p" if height else "source",
                "height": height,
                "http_headers": {"Referer": url},
            })

        if not formats:
            raise ExtractorError(
                "No Around.xxx media URLs found on the page", expected=True)

        formats.sort(key=lambda item: item.get("height") or 0, reverse=True)
        return {
            "id": video_id,
            "title": title,
            "description": description,
            "thumbnail": thumbnail,
            "duration": duration,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
            "http_headers": {"Referer": url},
        }

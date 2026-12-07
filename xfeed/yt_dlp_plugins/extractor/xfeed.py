"""yt-dlp extractor for xfeed.com.

Xfeed pages expose the media URL and metadata as plain JavaScript globals:
``window.EMBED_URL`` (HLS master playlist), ``window.VIDEO_INFO`` and
``window.EMBED_*``.  The generic extractor does not understand the custom
player, so this plugin reads those globals directly.
"""

from __future__ import annotations

import datetime
import html
import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    url_or_none,
    urljoin,
)

__all__ = ["XfeedIE"]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


def _clean_text(value):
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return " ".join(html.unescape(text).split())


def _js_string(webpage, key):
    match = re.search(
        rf"\b{re.escape(key)}\s*:\s*(\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')",
        webpage,
        re.S,
    )
    if not match:
        return None
    raw = match.group(1)
    try:
        return json.loads(raw) if raw.startswith('"') else raw[1:-1]
    except (TypeError, ValueError):
        return raw[1:-1]


def _js_int(webpage, key):
    match = re.search(
        rf"\b{re.escape(key)}\s*[:=]\s*parseInt\(\s*[\"'](\d+)", webpage)
    if match:
        return int(match.group(1))
    match = re.search(rf"\b{re.escape(key)}\s*[:=]\s*(\d+)", webpage)
    return int(match.group(1)) if match else None


def _js_json(webpage, key):
    match = re.search(
        rf"\b{re.escape(key)}\s*[:=]\s*(\[[^\]]*\]|\{{.*?\}})", webpage, re.S)
    if not match:
        return None
    try:
        return json.loads(match.group(1))
    except (TypeError, ValueError):
        return None


def _meta(webpage, prop):
    match = re.search(
        rf'<meta[^>]+(?:property|name)=["\']{re.escape(prop)}["\'][^>]+'
        rf'content=["\']([^"\']*)',
        webpage,
        re.I,
    )
    return html.unescape(match.group(1)).strip() if match else None


class XfeedIE(InfoExtractor):
    _VALID_URL = r"""(?x)
        https?://(?:(?:www|[a-z]{2})\.)?xfeed\.com/
        (?:(?:video|v|embed)/(?P<id>[^/?#]+))
    """
    _TESTS = [{
        "url": (
            "https://xfeed.com/video/Sauna-prg-4P-foursome-XQAc"
            "?utm_source=tt&utm_medium=tt_referral&utm_campaign=tt"
        ),
        "info_dict": {
            "id": "618323",
            "ext": "mp4",
            "title": "Sauna prg 4P foursome",
            "duration": 2773,
            "upload_date": "20260201",
            "age_limit": 18,
        },
        "params": {"skip_download": True},
    }]

    def _real_extract(self, url):
        display_id = self._match_id(url)
        webpage = self._download_webpage(
            url, display_id, note="Downloading video page",
            headers={"User-Agent": _USER_AGENT})

        video_id = int_or_none(
            self._search_regex(
                r"window\.VIDEO_ID\s*=\s*(\d+)", webpage,
                "video id", default=None)
            or _js_int(webpage, "video_id"))
        if video_id is None:
            raise ExtractorError("Unable to extract video id", expected=True)

        hls_url = url_or_none(self._search_regex(
            r'window\.EMBED_URL\s*=\s*["\']([^"\']+)["\']',
            webpage, "HLS URL", default=None))
        formats = []
        headers = {
            "User-Agent": _USER_AGENT,
            "Referer": url,
        }
        if hls_url:
            formats = self._extract_m3u8_formats(
                hls_url, video_id, "mp4", m3u8_id="hls", fatal=False,
                headers=headers)
        if not formats:
            direct_url = url_or_none(
                _js_string(webpage, "d_url")
                or self._search_regex(
                    r'window\.EMBED_URL\s*=\s*["\']([^"\']+)["\']',
                    webpage, "media URL", default=None))
            if direct_url:
                formats.append({
                    "url": direct_url,
                    "ext": determine_ext(direct_url, "mp4"),
                    "http_headers": headers,
                })
        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True)

        titles = _js_json(webpage, "EMBED_TITLES") or []
        title = (
            next((item for item in titles if item), None)
            or _js_string(webpage, "title")
            or _meta(webpage, "og:title")
            or self._html_extract_title(webpage, default=None)
        )
        if isinstance(title, str):
            title = _clean_text(title)
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        page_url = (
            url_or_none(_meta(webpage, "og:url"))
            or self._og_search_url(webpage, default=None)
            or url)
        thumbnail = (
            url_or_none(_meta(webpage, "og:image"))
            or self._og_search_thumbnail(webpage, default=None))

        duration = _js_int(webpage, "EMBED_DURATION")
        if duration is None:
            duration = _js_int(webpage, "duration")

        upload_date = None
        added = _js_int(webpage, "EMBED_ADDED")
        if added is None:
            added = _js_int(webpage, "add")
        if added:
            upload_date = datetime.datetime.fromtimestamp(
                added, datetime.timezone.utc).strftime("%Y%m%d")

        tags = _js_json(webpage, "tags") or []
        if not isinstance(tags, list):
            tags = []

        return {
            "id": str(video_id),
            "display_id": display_id,
            "title": title,
            "formats": formats,
            "webpage_url": page_url,
            "description": (
                _js_string(webpage, "description")
                or _meta(webpage, "og:description")
                or self._og_search_description(webpage, default=None)
            ),
            "thumbnail": thumbnail,
            "duration": duration,
            "upload_date": upload_date,
            "age_limit": 18,
            "tags": [str(tag) for tag in tags if tag],
            "uploader": _js_string(webpage, "user_nickname"),
        }

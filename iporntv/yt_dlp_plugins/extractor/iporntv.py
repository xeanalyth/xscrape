"""yt-dlp extractor for iporntv.net (iPornTV).

The watch page embeds a JW Player config whose ``sources`` entry is an HLS
playlist even though the URL path ends in ``.mp4/``.  The generic extractor
treats that URL as a direct MP4 and downloads the tiny playlist document, so
this plugin labels it correctly and expands the HLS variants.
"""

from __future__ import annotations

import html
import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    parse_duration,
    parse_iso8601,
    url_or_none,
    urljoin,
)

__all__ = ["IPornTVIE"]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


def _json_ld(webpage, wanted):
    for match in re.finditer(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>'
        r"(.*?)</script>",
        webpage,
        re.S | re.I,
    ):
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item, dict) and item.get("@type") == wanted:
                return item
    return {}


def _meta(webpage, prop):
    match = re.search(
        rf'<meta[^>]+(?:property|name)=["\']{re.escape(prop)}["\'][^>]+'
        rf'content=["\']([^"\']*)',
        webpage,
        re.I,
    )
    return html.unescape(match.group(1)).strip() if match else None


def _split_keywords(value):
    if isinstance(value, list):
        items = value
    else:
        items = str(value or "").split(",")
    result = []
    seen = set()
    for item in items:
        text = " ".join(str(item or "").split())
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def _upload_date(value):
    timestamp = parse_iso8601(str(value or ""))
    if timestamp is None:
        return None
    import datetime
    return datetime.datetime.fromtimestamp(
        timestamp, datetime.timezone.utc).strftime("%Y%m%d")


class IPornTVIE(InfoExtractor):
    _VALID_URL = r"""(?x)
        https?://(?:(?:[a-z]{2}|www)\.)*iporntv\d*\.(?:net|com|tv)/
        (?:
            video/(?P<id>\d+)(?:/[^/?#]+)?
            | embed/(?P<embed_id>\d+)
        )
    """
    _TESTS = [{
        "url": (
            "https://iporntv.net/video/486906/"
            "pov-trans-girl-takes-a-facial-after-her-ass-gets-stuffed/"
        ),
        "info_dict": {
            "id": "486906",
            "ext": "mp4",
            "title": "POV trans girl takes a facial after her ass gets stuffed",
            "duration": 511,
            "upload_date": "20220430",
            "age_limit": 18,
        },
        "params": {"skip_download": True},
    }]

    def _source_formats(self, webpage, page_url, video_id):
        formats = []
        seen = set()
        headers = {"User-Agent": _USER_AGENT, "Referer": page_url}
        for match in re.finditer(
                r"""file\s*:\s*(["'])(?P<file>.*?)\1""",
                webpage, re.S):
            source_url = urljoin(
                page_url, html.unescape(match.group("file")).replace("\\/", "/"))
            if not source_url or source_url in seen:
                continue
            seen.add(source_url)
            tail = webpage[match.end():match.end() + 300]
            type_match = re.search(
                r"""type\s*:\s*(["'])(?P<type>.*?)\1""", tail, re.S | re.I)
            source_type = (type_match.group("type") if type_match else "").lower()
            is_hls = (
                "hls" in source_type
                or "mpegurl" in source_type
                or determine_ext(source_url) == "m3u8"
            )
            if is_hls:
                formats.extend(self._extract_m3u8_formats(
                    source_url, video_id, "mp4", m3u8_id="hls",
                    fatal=False, headers=headers))
            else:
                formats.append({
                    "url": source_url,
                    "ext": determine_ext(source_url, "mp4"),
                    "http_headers": headers,
                })
        return formats

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group("id") or mobj.group("embed_id")

        webpage = self._download_webpage(
            url, video_id, note="Downloading video page",
            headers={"User-Agent": _USER_AGENT})

        video = _json_ld(webpage, "VideoObject")
        title = (
            video.get("name")
            or _meta(webpage, "og:title")
            or self._html_extract_title(webpage, default=None)
        )
        if isinstance(title, str):
            title = " ".join(title.split())
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        page_url = (
            _meta(webpage, "og:url")
            or self._og_search_url(webpage, default=None)
            or url
        )
        formats = self._source_formats(webpage, page_url, video_id)
        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True)

        thumbnails = video.get("thumbnailUrl") or _meta(webpage, "og:image")
        if isinstance(thumbnails, str):
            thumbnails = [thumbnails]
        thumbnail = next(
            (urljoin(page_url, item) for item in thumbnails if item), None)

        duration = parse_duration(video.get("duration"))
        if duration is None:
            duration = int_or_none(_meta(webpage, "video:duration"))

        upload_date = _upload_date(video.get("uploadDate"))
        if upload_date is None:
            upload_date = _upload_date(_meta(webpage, "video:release_date"))

        keywords = _split_keywords(video.get("keywords"))

        return {
            "id": video_id,
            "title": title,
            "formats": formats,
            "webpage_url": page_url,
            "description": (
                video.get("description")
                or _meta(webpage, "og:description")
                or self._og_search_description(webpage, default=None)
            ),
            "thumbnail": thumbnail,
            "duration": duration,
            "upload_date": upload_date,
            "age_limit": 18,
            "tags": keywords,
        }

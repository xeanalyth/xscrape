"""yt-dlp extractor for anyporn.com.

The watch page embeds a player ``sources`` object mapping quality heights
(usually 360 and 720) to signed MP4 URLs.  The page's schema.org
``VideoObject`` JSON-LD also carries a 360p ``contentUrl`` fallback, title,
thumbnail, duration and upload date.

There is no bundled AnyPorn extractor, so this plugin is the only IE for the
site.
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
    url_or_none,
    urljoin,
)

__all__ = ["AnyPornIE"]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_BASE = "https://anyporn.com"


def _clean_text(value):
    text = re.sub(r"(?is)<br\s*/?>", "\n", str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return " ".join(text.split()) or None


def _attr(tag, name):
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1",
        tag or "", re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _meta(webpage, *names):
    wanted = {name.casefold() for name in names}
    for tag in re.findall(r"<meta\b[^>]*>", webpage or "", re.I | re.S):
        key = _attr(tag, "property") or _attr(tag, "name") or ""
        if key.casefold() in wanted:
            value = _attr(tag, "content")
            if value:
                return value
    return None


def _json_ld(webpage, wanted):
    for match in re.finditer(
            r"<script[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>", webpage or "", re.S | re.I):
        try:
            data = json.loads(match.group(1).strip(), strict=False)
        except (TypeError, ValueError):
            continue
        items = data if isinstance(data, list) else [data]
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            items = data["@graph"]
        for item in items:
            if isinstance(item, dict) and str(
                    item.get("@type") or "").casefold() == wanted.casefold():
                return item
    return {}


def _clean_title(value):
    text = _clean_text(value)
    if not text:
        return None
    text = re.sub(r"(?i)\s*\|\s*any\s*porn\s*$", "", text).strip()
    text = re.sub(r"(?i)\s*-\s*anyporn(?:\.com)?\s*$", "", text).strip()
    return text or None


def _upload_date(value):
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", str(value or ""))
    if not match:
        return None
    year, month, day = (int(part) for part in match.groups())
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    return f"{year:04d}{month:02d}{day:02d}"


def _source_urls(webpage):
    """Yield (height, url) pairs from the player ``sources`` object."""
    block_match = re.search(
        r"\bsources\s*=\s*\{(.*?)\}", webpage or "", re.S | re.I)
    block = block_match.group(1) if block_match else ""
    for match in re.finditer(
            r"(\d{3,4})\s*:\s*([\"'])([^\"']+\.mp4[^\"']*)\2",
            block, re.S | re.I):
        height = int(match.group(1))
        url = html.unescape(match.group(3)).replace("\\/", "/")
        yield height, url


class AnyPornIE(InfoExtractor):
    IE_NAME = "anyporn"
    _VALID_URL = (
        r"https?://(?:www\.|m\.)?anyporn\.com/"
        r"(?:embed/)?(?P<id>\d+)/?(?:[?#].*)?$"
    )
    _TESTS = [{
        "url": "https://anyporn.com/4003/",
        "info_dict": {
            "id": "4003",
            "ext": "mp4",
            "title": "Teen Chick Gets Tied Up in the Locker Room",
            "duration": 495,
            "upload_date": "20121104",
            "age_limit": 18,
        },
        "params": {"skip_download": True},
    }]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        canonical_url = f"{_BASE}/{video_id}/"
        webpage = self._download_webpage(
            canonical_url, video_id,
            headers={"User-Agent": _USER_AGENT, "Referer": f"{_BASE}/"})

        video = _json_ld(webpage, "VideoObject")
        webpage_url = (
            _meta(webpage, "og:url") or canonical_url)

        title = (
            _clean_title(video.get("name"))
            or _clean_title(_meta(webpage, "og:title"))
            or _clean_title(self._html_extract_title(webpage, default=None))
        )
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        thumbnail = video.get("thumbnailUrl") or _meta(webpage, "og:image")
        if isinstance(thumbnail, list):
            thumbnail = thumbnail[0] if thumbnail else None
        thumbnail = url_or_none(urljoin(webpage_url, str(thumbnail or "")))

        formats = []
        seen = set()
        headers = {"User-Agent": _USER_AGENT, "Referer": canonical_url}
        for height, raw_url in _source_urls(webpage):
            source_url = urljoin(webpage_url, raw_url)
            if not source_url or source_url in seen:
                continue
            seen.add(source_url)
            formats.append({
                "url": source_url,
                "format_id": f"{height}p",
                "ext": determine_ext(source_url, "mp4"),
                "height": height,
                "http_headers": headers,
            })
        content_url = urljoin(
            webpage_url, str(video.get("contentUrl") or "").replace("\\/", "/"))
        if content_url and content_url not in seen:
            seen.add(content_url)
            formats.append({
                "url": content_url,
                "format_id": "360p",
                "ext": determine_ext(content_url, "mp4"),
                "height": 360,
                "http_headers": headers,
            })
        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True)

        duration = parse_duration(video.get("duration"))
        if duration is None:
            duration = int_or_none(_meta(webpage, "video:duration"))
        upload_date = _upload_date(video.get("uploadDate"))
        if upload_date is None:
            upload_date = _upload_date(
                _meta(webpage, "video:release_date"))

        description = (
            _clean_text(video.get("description"))
            or _clean_text(_meta(webpage, "description"))
            or _clean_text(_meta(webpage, "og:description"))
        )

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "webpage_url": webpage_url,
            "thumbnail": thumbnail,
            "duration": duration,
            "upload_date": upload_date,
            "description": description,
            "age_limit": 18,
        }
        studio = _meta(webpage, "og:site_name")
        if studio:
            info["uploader"] = studio.split(":")[0].strip()
        return {key: value for key, value in info.items()
                if value not in (None, "", [], {})}

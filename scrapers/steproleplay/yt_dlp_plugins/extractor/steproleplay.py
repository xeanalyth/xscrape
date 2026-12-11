"""yt-dlp extractor plugin for steproleplay.com.

Scene pages carry a schema.org ``VideoObject`` JSON-LD block.  The direct
media field is an HLS manifest (``embedUrl``/``contentURL``).  The on-page
player is injected by an ad SDK, so the JSON-LD URL is the only source this
plugin can resolve without a browser.

The CDN has returned HTTP 404 for some/all manifests during development, even
though the metadata is present.  When that happens the plugin reports an
expected error naming the failing URL and includes the underlying HTTP/parser
error instead of replacing it with a generic "no formats" message.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/steproleplay
    ln -s "$PWD/yt_dlp_plugins" \
        ~/.config/yt-dlp/plugins/steproleplay/yt_dlp_plugins
"""

from __future__ import annotations

import html
import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    parse_iso8601,
    urljoin,
)

__all__ = ["StepRoleplayIE"]

BASE = "https://steproleplay.com"
LD_JSON_RE = re.compile(
    r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)


def _clean(value):
    if value is None:
        return None
    text = re.sub(r"<[^>]+>", " ", str(value))
    text = html.unescape(text)
    return " ".join(text.split()).strip() or None


def _parse_date(value):
    timestamp = parse_iso8601(str(value or ""))
    if timestamp is None:
        return None
    import datetime
    return datetime.datetime.fromtimestamp(
        timestamp, datetime.timezone.utc).strftime("%Y%m%d")


def _duration(value):
    text = str(value or "").strip()
    match = re.fullmatch(
        r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?",
        text, re.I)
    if not match:
        return None
    days, hours, minutes, seconds = (int(part or 0) for part in match.groups())
    total = days * 86400 + hours * 3600 + minutes * 60 + seconds
    return total or None


def _video_object(webpage):
    for match in LD_JSON_RE.finditer(webpage):
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if (isinstance(item, dict)
                    and str(item.get("@type", "")).casefold()
                    == "videoobject"):
                return item
    return None


class StepRoleplayIE(InfoExtractor):
    IE_NAME = "StepRoleplay"
    _VALID_URL = (
        r"https?://(?:www\.)?steproleplay\.com/"
        r"(?:videos/(?P<id>[^/?#]+)/(?P<slug>[^/?#]+)"
        r"|video/(?P<page_slug>[^/?#]+))"
    )
    _TESTS = [{
        "url": (
            "https://steproleplay.com/videos/89glwc/"
            "pornbox-greta-foss-100-hellslowed-down-by-30-but-still-rough-"
            "with-tp-fisting-pee-tp-dp-porn-video/"
        ),
        "info_dict": {
            "id": "89glwc",
            "title": (
                "Pornbox Greta Foss 100 Hellslowed Down By 30 But Still "
                "Rough With Tp Fisting Pee Tp Dp Porn Video"
            ),
            "duration": 3977,
            "upload_date": "20261115",
            "age_limit": 18,
        },
        "params": {"skip_download": True},
    }]

    def _real_extract(self, url):
        match = self._match_valid_url(url)
        video_id = match.group("id") or match.group("page_slug")
        slug = match.group("slug") or match.group("page_slug")
        webpage = self._download_webpage(url, video_id)
        data = _video_object(webpage)
        if not data:
            raise ExtractorError(
                "Scene page has no VideoObject metadata", expected=True)

        title = _clean(data.get("name"))
        if not title:
            title = self._og_search_title(webpage, default=None)
        if not title:
            title = slug.replace("-", " ")
        title = re.sub(
            r"(?i)\s*\|\s*steproleplay\.com\s*$", "", title).strip()

        media_url = _clean(data.get("embedUrl") or data.get("contentURL"))
        if not media_url:
            raise ExtractorError(
                "Scene metadata has no embedUrl or contentURL", expected=True)
        media_url = urljoin(url, media_url)

        ext = determine_ext(media_url.split("?")[0])
        if ext == "m3u8":
            try:
                formats = self._extract_m3u8_formats(
                    media_url, video_id, "mp4", m3u8_id="hls", fatal=True)
            except ExtractorError as error:
                message = getattr(error, "orig_msg", None) or str(error)
                raise ExtractorError(
                    f"Media manifest is unavailable: {media_url}: {message}",
                    expected=True) from error
        elif ext == "mpd":
            try:
                formats = self._extract_mpd_formats(
                    media_url, video_id, mpd_id="dash", fatal=True)
            except ExtractorError as error:
                message = getattr(error, "orig_msg", None) or str(error)
                raise ExtractorError(
                    f"Media manifest is unavailable: {media_url}: {message}",
                    expected=True) from error
        else:
            formats = [{
                "url": media_url,
                "ext": ext or "mp4",
                "format_id": "source",
                "http_headers": {"Referer": url},
            }]

        if not formats:
            raise ExtractorError(
                f"Media manifest is unavailable: {media_url}", expected=True)

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
        }

        thumbnail = data.get("thumbnailUrl")
        if isinstance(thumbnail, list):
            thumbnail = next(iter(thumbnail), None)
        if thumbnail:
            info["thumbnail"] = urljoin(url, str(thumbnail))

        duration = _duration(data.get("duration"))
        if duration:
            info["duration"] = duration

        upload_date = _parse_date(data.get("uploadDate"))
        if upload_date:
            info["upload_date"] = upload_date

        description = _clean(data.get("description"))
        if description and description.casefold() != title.casefold():
            info["description"] = description

        tags = [
            _clean(name)
            for name in re.findall(
                r'<a\b[^>]*href="[^"]*/tags/[^"]*"[^>]*>(.*?)</a>',
                webpage, re.S | re.I)
        ]
        tags = [tag for tag in tags if tag]
        if tags:
            info["tags"] = tags

        return info

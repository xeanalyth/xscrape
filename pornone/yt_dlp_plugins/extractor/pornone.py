"""yt-dlp extractor plugin for pornone.com.

PornOne (formerly vPorn) puts schema.org ``VideoObject`` JSON-LD on the watch
page, but the watch player itself is hidden behind an age-verification sheet
and does not expose a media URL in the static HTML.

The public embed page does expose the media without the age gate::

    https://pornone.com/embed/<id>/

It contains a plain Video.js ``<source>`` tag pointing at a short-lived
``s*.pornone.com`` MP4.  The plugin therefore reads metadata from the watch
page and formats from the embed page.  No CAPTCHA, cookies or browser are
needed for this path at the time of writing.

Install from this folder::

    mkdir -p ~/.config/yt-dlp/plugins/pornone
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/pornone/yt_dlp_plugins
"""

from __future__ import annotations

import datetime
import html
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    extract_attributes,
    int_or_none,
    unified_timestamp,
    urljoin,
)

__all__ = ["PornOneIE"]

_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _parse_iso_duration(value):
    """Convert a schema.org ``P0DT0H40M21S`` duration to seconds."""
    match = re.fullmatch(
        r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?",
        str(value or "").strip(), re.IGNORECASE)
    if not match:
        return None
    days, hours, minutes, seconds = match.groups()
    if not any((days, hours, minutes, seconds)):
        return None
    return int(
        int(days or 0) * 86400 + int(hours or 0) * 3600
        + int(minutes or 0) * 60 + float(seconds or 0))


def _clean_text(value):
    return html.unescape(re.sub(r"<[^>]+>", " ", value or "")).strip()


def _absolute_url(value, base="https://pornone.com/"):
    value = html.unescape(str(value or "")).strip()
    if not value:
        return None
    if value.startswith("//"):
        value = "https:" + value
    return urljoin(base, value)


def _split_list(value):
    names = []
    for item in value or []:
        name = _clean_text(item).rstrip(",").strip()
        if name and name not in names:
            names.append(name)
    return names


class PornOneIE(InfoExtractor):
    _VALID_URL = r"""(?x)
        https?://(?:www\.)?pornone\.com/
        (?:
            (?:[a-z]{2}(?:-[a-z]{2})?/)?
            (?:
                myvideo/[^/?#]+/
                |
                embed/
                |
                [^/?#]+/[^/?#]+/
            )?
            (?P<id>\d+)
        )
    """
    _TESTS = [{
        "url": (
            "https://pornone.com/myvideo/"
            "lilly-james-when-dad-is-away/278298257/"
        ),
        "info_dict": {
            "id": "278298257",
            "ext": "mp4",
            "title": "Lilly James When Dad Is Away2",
            "duration": 2421,
            "upload_date": "20230206",
            "age_limit": 18,
            "thumbnail": r"re:^https?://th-eu\d\.pornone\.com/t/57/278298257/",
            "uploader": "viejosebas",
        },
        "params": {"skip_download": True},
    }, {
        "url": "https://pornone.com/embed/278298257/",
        "only_matching": True,
    }, {
        "url": (
            "https://pornone.com/stranger/"
            "fucked-by-stranger-in-the-van-hd-video/281228111/"
        ),
        "only_matching": True,
    }]

    def _json_ld_video(self, webpage, video_id):
        for match in re.finditer(
                r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>'
                r'(.*?)</script>', webpage, re.S | re.I):
            data = self._parse_json(match.group(1), video_id, fatal=False)
            candidates = data if isinstance(data, list) else [data]
            for item in candidates:
                if (isinstance(item, dict)
                        and item.get("@type") == "VideoObject"):
                    return item
        return None

    def _extract_formats(self, embed_page, page_url):
        formats = []
        seen = set()
        for tag in re.findall(
                r"<source\b[^>]*>", embed_page, re.IGNORECASE):
            attrs = extract_attributes(tag)
            url = html.unescape(attrs.get("src") or "").strip()
            if not url or url in seen:
                continue
            seen.add(url)
            url = _absolute_url(url)

            label = (attrs.get("label") or attrs.get("res") or "").strip()
            height = int_or_none(attrs.get("res"))
            if not height:
                match = re.search(r"(\d{3,4})p", label, re.IGNORECASE)
                height = int_or_none(match.group(1)) if match else None

            mime = str(attrs.get("type") or "").lower()
            ext = determine_ext(urllib.parse.urlsplit(url).path)
            if not ext:
                ext = "m3u8" if "mpegurl" in mime else "mp4"

            fmt = {
                "url": url,
                "format_id": label or (f"{height}p" if height else
                                       f"format-{len(formats)}"),
                "format_note": label or None,
                "ext": ext,
                "http_headers": {
                    "Referer": page_url,
                    "User-Agent": _USER_AGENT,
                },
            }
            if height:
                fmt["height"] = height
                fmt["preference"] = height
            formats.append(fmt)
        return formats

    def _fallback_formats(self, webpage, page_url):
        formats = []
        seen = set()
        for match in re.finditer(
                r'(?:https?:)?//[^"\'\s<>]+?\.(?:mp4|m3u8)'
                r'(?:\?[^"\'\s<>]*)?', webpage, re.IGNORECASE):
            url = _absolute_url(match.group(0))
            if url in seen:
                continue
            seen.add(url)
            formats.append({
                "url": url,
                "format_id": f"format-{len(formats)}",
                "ext": determine_ext(
                    urllib.parse.urlsplit(url).path) or "mp4",
                "http_headers": {
                    "Referer": page_url,
                    "User-Agent": _USER_AGENT,
                },
            })
        return formats

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group("id")
        parts = [
            part for part in urllib.parse.urlsplit(url).path.split("/")
            if part
        ]
        display_id = video_id if len(parts) < 2 else parts[-2]
        is_embed = "/embed/" in urllib.parse.urlsplit(url).path

        embed_page = None
        if not is_embed:
            page_url = url
            webpage = self._download_webpage(
                page_url, video_id, note="Downloading video page",
                headers={"User-Agent": _USER_AGENT})
        else:
            embed_page = self._download_webpage(
                url, video_id, note="Downloading embed page",
                headers={"User-Agent": _USER_AGENT})
            initial_url = self._html_search_regex(
                r'<link[^>]+rel=["\']canonical["\'][^>]+'
                r'href=["\'](?P<url>[^"\']+)["\']',
                embed_page, "canonical URL", default=None)
            page_url = initial_url or url
            webpage = (
                self._download_webpage(
                    page_url, video_id, note="Downloading video page",
                    headers={
                        "User-Agent": _USER_AGENT,
                        "Referer": url,
                    })
                if initial_url else embed_page)

        video_ld = self._json_ld_video(webpage, video_id) or {}

        # Current watch pages put every available MP4 quality in the player's
        # <source> tags (often including 1080p). Older / myvideo pages only
        # expose the 480p file, so fall back to the public embed page.
        formats = self._extract_formats(webpage, page_url)
        if not formats:
            embed_url = f"https://pornone.com/embed/{video_id}/"
            if embed_page is None:
                embed_page = self._download_webpage(
                    embed_url, video_id, note="Downloading embed page",
                    headers={
                        "User-Agent": _USER_AGENT,
                        "Referer": page_url,
                    })
            formats = self._extract_formats(embed_page, page_url)
        if not formats:
            formats = self._fallback_formats(webpage, page_url)
        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True)

        title = (video_ld.get("name")
                 or self._og_search_title(webpage, default=None)
                 or self._html_extract_title(webpage, default=None))
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        thumbnails = video_ld.get("thumbnailUrl") or []
        if isinstance(thumbnails, str):
            thumbnails = [thumbnails]
        thumbnail = next(
            (_absolute_url(item, page_url) for item in thumbnails if item),
            None)
        if not thumbnail:
            thumbnail = self._og_search_thumbnail(webpage, default=None)

        upload_date = None
        timestamp = unified_timestamp(video_ld.get("uploadDate"))
        if timestamp is not None:
            upload_date = datetime.datetime.fromtimestamp(
                timestamp, datetime.timezone.utc).strftime("%Y%m%d")

        uploader = uploader_url = None
        for match in re.finditer(
                r'<a[^>]+href=["\'](?P<href>/submitted/[^"\']+)["\'][^>]*>'
                r'(?P<name>[^<]+)</a>', webpage):
            name = _clean_text(match.group("name"))
            if name:
                uploader = name
                uploader_url = _absolute_url(match.group("href"))
                break

        categories = _split_list(re.findall(
            r'<a\b[^>]*\bid=["\']cat\d+["\'][^>]*>(.*?)</a>',
            webpage, re.S | re.I))
        tags = _split_list(re.findall(
            r'<a\b[^>]*\bid=["\']tag\d+["\'][^>]*>(.*?)</a>',
            webpage, re.S | re.I))

        statistics = video_ld.get("interactionStatistic") or {}

        info = {
            "id": video_id,
            "display_id": display_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": page_url,
            "thumbnail": thumbnail,
            "description": video_ld.get("description"),
            "duration": _parse_iso_duration(video_ld.get("duration")),
            "upload_date": upload_date,
            "timestamp": timestamp,
            "view_count": int_or_none(
                statistics.get("userInteractionCount")),
            "categories": categories,
            "tags": categories + [
                tag for tag in tags if tag not in categories],
        }
        if uploader:
            info["uploader"] = uploader
        if uploader_url:
            info["uploader_url"] = uploader_url
        return info

"""yt-dlp extractor plugin for yousex.me.

YouSex is an aggregator: its own pages carry the metadata and poster, while
playback is an XVideos (or XNXX) embed served by the site's player host
``e.xv-cdn.net``.  The scene page exposes the encoded XVideos id, and the
player's public resolver returns a page with the HLS playlist and MP4 URL.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/yousex
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/yousex/yt_dlp_plugins
"""

from __future__ import annotations

import html
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, int_or_none

__all__ = ["YouSexIE"]

_EMBED_RE = re.compile(
    r"var\s+video_embed\s*=\s*['\"](?P<url>[^'\"]+)['\"]", re.I)
_IFRAME_RE = re.compile(
    r"<iframe\b[^>]*\bsrc=['\"](?P<url>https?://e\.xv-cdn\.net/[^'\"]+)['\"]",
    re.I)
_VIDEO_DATA_RE = re.compile(
    r"var\s+video_data\s*=\s*'(?P<json>\{.*?\})'\s*;", re.S)
_HLS_RE = re.compile(r"setVideoHLS\('(?P<url>[^']+)'\)")
_MP4_RE = re.compile(r"setVideoUrl(?:High|Low)\('(?P<url>[^']+)'\)")

_RESOLVER = "https://s2.webproxy.click/api/"
_PLAYER_REFERER = "https://e.xv-cdn.net/"
_MEDIA_REFERER = "https://www.xvideos.com/"


def _query_value(url, key):
    try:
        values = urllib.parse.parse_qs(
            urllib.parse.urlsplit(html.unescape(url)).query).get(key)
    except ValueError:
        return None
    return values[0] if values else None


def _upload_date(value):
    match = re.search(r"(\d{4})-(\d{2})-(\d{2})", str(value or ""))
    return "".join(match.groups()) if match else None


class YouSexIE(InfoExtractor):
    IE_NAME = "yousex"
    _VALID_URL = r"""(?x)
        https?://(?:www\.)?yousex\.me/
        (?:id-|embed/)(?P<id>\d+)
        (?:/[^?#]*)?/?(?:[?#].*)?$
    """
    _TESTS = [
        {
            "url": (
                "https://yousex.me/id-92804131/"
                "real-cheating-friends-fuck-my-wife-in-the-ass/"
            ),
            "info_dict": {
                "id": "92804131",
                "ext": "mp4",
                "title": (
                    "Real cheating. Friends fuck my wife in the ass"),
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://yousex.me/embed/92804131",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(
            url, video_id, note="Downloading video page")

        page_url = self._search_regex(
            r'<link\b[^>]*\brel=["\']?canonical["\']?[^>]*'
            r'\bhref=["\']([^"\']+)["\']',
            webpage, "canonical URL", default=url, flags=re.I)

        embed_url = None
        match = _EMBED_RE.search(webpage)
        if match:
            embed_url = html.unescape(match.group("url"))
        if not embed_url:
            match = _IFRAME_RE.search(webpage)
            if match:
                embed_url = html.unescape(match.group("url"))
        if not embed_url:
            embed_url = self._og_search_property(
                "video", webpage, default=None)

        encoded_id = _query_value(embed_url, "e") if embed_url else None
        xnxx_id = _query_value(embed_url, "xn") if embed_url else None
        numeric_embed = bool(
            embed_url and re.search(r"(?:[?&]id=)\d+", embed_url))

        video_data = {}
        match = _VIDEO_DATA_RE.search(webpage)
        if match:
            video_data = self._parse_json(
                match.group("json"), video_id, fatal=False) or {}

        title = (
            self._og_search_title(webpage, default=None)
            or self._html_extract_title(webpage, default=None))
        title = re.sub(
            r"(?i)\s*[-\u2013|]\s*YouSexMe\s*$", "", title or "").strip()
        title = title or self._og_search_title(webpage, default=None)
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        formats = []
        if encoded_id or numeric_embed:
            source_id = encoded_id or video_id
            formats = self._resolve_formats(source_id, video_id)
        elif xnxx_id:
            formats = self._resolve_formats(
                xnxx_id, video_id, site="www.xnxx.com", prefix="video-")

        if not formats:
            # The site's own resolver can disagree with XVIDEOS availability;
            # let the official extractor have a go before giving up.
            if encoded_id:
                return self.url_result(
                    f"https://www.xvideos.com/video.{encoded_id}/video",
                    ie="XVideos")
            if xnxx_id:
                return self.url_result(
                    f"https://www.xnxx.com/video-{xnxx_id}/video",
                    ie="XNXX")
            if numeric_embed:
                return self.url_result(
                    f"https://www.xvideos.com/video{video_id}/video",
                    ie="XVideos")
            raise ExtractorError(
                "No playable XVideos/XNXX embed found on the page",
                expected=True)

        thumbnail = self._og_search_thumbnail(webpage, default=None)
        if not thumbnail and video_data.get("thumb"):
            thumbnail = video_data.get("thumb")

        tags = [
            part.strip()
            for part in str(
                self._html_search_meta(
                    "video:tags", webpage, default="")).split(",")
            if part.strip()
        ]

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": page_url,
        }
        if thumbnail:
            info["thumbnail"] = thumbnail
        if tags:
            info["tags"] = tags
        duration = int_or_none(video_data.get("duration"))
        if duration:
            info["duration"] = duration
        if video_data.get("source"):
            info["uploader"] = video_data["source"]
        date = self._html_search_regex(
            r'"datePublished"\s*:\s*"([^"]+)"',
            webpage, "upload date", default=None)
        upload_date = _upload_date(date)
        if upload_date:
            info["upload_date"] = upload_date
        return info

    def _resolve_formats(self, source_id, video_id, site="www.xvideos.com",
                         prefix="video."):
        resolver_url = f"{_RESOLVER}{site}/{prefix}{source_id}/video"
        webpage = self._download_webpage(
            resolver_url,
            video_id,
            note="Resolving player sources",
            headers={"Referer": _PLAYER_REFERER},
            fatal=False,
        )
        if not webpage:
            return []

        formats = []
        hls_url = None
        match = _HLS_RE.search(webpage)
        if match:
            hls_url = html.unescape(match.group("url"))
            try:
                formats.extend(self._extract_m3u8_formats(
                    hls_url,
                    video_id,
                    "mp4",
                    m3u8_id="hls",
                    headers={"Referer": _MEDIA_REFERER},
                    fatal=False,
                ))
            except ExtractorError:
                pass

        seen = set()
        for mp4_url in _MP4_RE.findall(webpage):
            mp4_url = html.unescape(mp4_url)
            if not mp4_url or mp4_url in seen:
                continue
            seen.add(mp4_url)
            ext = determine_ext(mp4_url)
            if ext in ("unknown_video", ""):
                ext = "mp4"
            formats.append({
                "url": mp4_url,
                "ext": ext,
                "format_id": "sd",
                "http_headers": {"Referer": _MEDIA_REFERER},
            })
        return formats

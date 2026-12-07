"""yt-dlp extractor plugin for xredwap.com.

xRedWap is a small mobile/WAP site.  Scene pages expose a plain HTML5 player
with one or more XVideos CDN MP4 sources under ``/xvid/video/<id>/<slug>``.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/xredwap
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/xredwap/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["XRedWapIE"]


def _clean_text(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", _html.unescape(str(value))).strip() or None


def _attr(tag, name):
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1", tag or "",
        re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


class XRedWapIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?xredwap\.com/xvid/video/(?P<id>[^/?#]+)"
    )
    _TESTS = [
        {
            "url": (
                "https://xredwap.com/xvid/video/.akedvm702f/lesbian_2"
            ),
            "info_dict": {
                "id": ".akedvm702f",
                "title": "Lesbian 2",
                "ext": "mp4",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)

        title = _clean_text(re.search(
            r"<div class='video_headline'[^>]*>(.*?)</div>",
            webpage, re.S | re.I).group(1)
            if re.search(r"<div class='video_headline'[^>]*>(.*?)</div>",
                         webpage, re.S | re.I) else None)
        if not title:
            title = self._html_extract_title(webpage, default=None)
        if not title:
            title = f"Video {video_id}"
        title = re.sub(r"\s*-\s*XRedWap\.CoM.*$", "", title, flags=re.I)

        sources = []
        for match in re.finditer(
                r"<(?:source|video)\b[^>]*\bsrc=[\"']([^\"']+)[\"']",
                webpage, re.I):
            sources.append(match.group(1))
        for match in re.finditer(
                r'<a\b[^>]*href=[\"\']([^\"\']+\.(?:mp4|m3u8)[^\"\']*)[\"\']',
                webpage, re.I):
            candidate = _html.unescape(match.group(1))
            if "xvideos-cdn.com" not in candidate and "/get_file/" not in candidate:
                continue
            sources.append(candidate)

        formats = []
        seen = set()
        for raw in sources:
            format_url = urljoin(url, _html.unescape(raw))
            if not format_url.startswith(("http://", "https://")):
                continue
            if format_url in seen:
                continue
            seen.add(format_url)
            ext = determine_ext(format_url)
            if ext == "unknown_video":
                ext = "mp4"
            path = urllib.parse.urlsplit(format_url).path
            if "/3gp/" in path:
                format_id = "3gp"
            elif "/mp4/" in path:
                format_id = "mp4"
            else:
                format_id = f"source-{len(formats) + 1}"
            formats.append({
                "url": format_url,
                "ext": ext,
                "format_id": format_id,
                "http_headers": {"Referer": url},
            })

        if not formats:
            raise ExtractorError(
                "No downloadable video sources found", expected=True)

        poster = _attr(
            re.search(r"(<video\b[^>]*>)", webpage, re.I).group(1)
            if re.search(r"(<video\b[^>]*>)", webpage, re.I) else "",
            "poster")
        if poster:
            poster = urljoin(url, poster)

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
        }
        if poster:
            info["thumbnail"] = poster
        return info

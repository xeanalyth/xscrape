"""yt-dlp extractor plugin for TPorn video pages.

tporn.xxx is an aggregator: the player embeds a partner URL (for example a
VideoPornL embed).  This plugin reads the page's schema.org VideoObject and
delegates the embed to yt-dlp's own extractors.  When the embed points at a
direct media file it is returned as a normal format.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/tporn
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/tporn/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext

__all__ = ["TpornIE"]

MEDIA_EXT_RE = re.compile(
    r"(?i)\.(?:mp4|m4v|webm|mov|mkv|flv|ts|m3u8)(?:$|\?)")


def _clean_text(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", _html.unescape(str(value))).strip() or None


def _json_ld_video(markup):
    for raw in re.findall(
            r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>'
            r'(.*?)</script>', markup or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip())
        except (ValueError, TypeError):
            continue
        items = data if isinstance(data, list) else [data]
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            items = data["@graph"]
        for item in items:
            if isinstance(item, dict) and str(
                    item.get("@type") or "").casefold() in (
                        "videoobject", "movie", "clip", "tvepisode"):
                return item
    return {}


class TpornIE(InfoExtractor):
    IE_NAME = "TPorn"
    _VALID_URL = (
        r"https?://(?:www\.)?tporn\.xxx/(?:[a-z]{2}/)?video/"
        r"(?P<id>\d+)/[^/?#]+/?")
    _TESTS = [
        {
            "url": (
                "https://tporn.xxx/en/video/49291410/"
                "deliverance-hot-wife-interrogation-episode-872/"
            ),
            "info_dict": {
                "id": "49291410",
                "title": "Deliverance Hot Wife Interrogation Episode 87",
            },
            "params": {"skip_download": True},
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        ld = _json_ld_video(webpage)

        title = _clean_text(ld.get("name"))
        if not title:
            title = self._og_search_title(webpage, default=None)
        title = re.sub(
            r"(?i)\s+by\s+.+?,\s*free\s+.*$", "", title or "").strip() or title

        embed_url = str(ld.get("embedUrl") or "").strip()
        if not embed_url:
            match = re.search(
                r'<div\b[^>]*class="[^"]*video__player[^"]*"[^>]*'
                r'data-src="([^"]+)"', webpage, re.I)
            if match:
                embed_url = _html.unescape(match.group(1))

        if not embed_url:
            raise ExtractorError(
                "TPorn page has no partner embed URL", expected=True)

        if MEDIA_EXT_RE.search(embed_url):
            ext = determine_ext(embed_url) or "mp4"
            return {
                "id": video_id,
                "title": title or f"Video {video_id}",
                "url": embed_url,
                "ext": ext,
                "http_headers": {"Referer": url},
                "age_limit": 18,
                "webpage_url": url,
            }

        return self.url_result(
            embed_url, video_title=title, video_id=video_id, ie_key=None)

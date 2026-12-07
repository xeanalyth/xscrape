"""yt-dlp extractor plugin for xxxbunker.com.

The scene page carries a schema.org ``VideoObject`` JSON-LD block and an iframe
pointing at ``/player/<id>``.  The player page contains the direct MP4 sources.
This plugin combines the two requests.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/xxxbunker
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/xxxbunker/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import json
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["XXXBunkerIE"]

RESERVED = (
    "categories|newest|toprated|mostviewed|ourfavorites|pornstars|search|"
    "rss|login|register|upload|dmca|terms|privacy|contact|about|blog"
)


def _clean_text(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", _html.unescape(str(value))).strip() or None


def _parse_duration(value):
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return int(value) or None
    text = str(value).strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    if text.startswith("P"):
        match = re.fullmatch(
            r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?",
            text, re.I)
        if match:
            days, hours, minutes, seconds = match.groups()
            total = (int(days or 0) * 86400 + int(hours or 0) * 3600
                     + int(minutes or 0) * 60 + float(seconds or 0))
            return int(total) or None
    return None


def _dedupe(values):
    out = []
    seen = set()
    for value in values:
        name = _clean_text(value)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            out.append(name)
    return out


def _ld_video(webpage):
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>", webpage or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip())
        except (ValueError, TypeError):
            continue
        items = data if isinstance(data, list) else [data]
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            items = data["@graph"]
        for item in items:
            if isinstance(item, dict) and \
                    str(item.get("@type", "")).casefold() == "videoobject":
                return item
    return {}


class XXXBunkerIE(InfoExtractor):
    _VALID_URL = (
        rf"https?://(?:www\.)?xxxbunker\.com/"
        rf"(?!(?:{RESERVED})(?:[/?#]|$))"
        r"(?P<id>(?:(?:player|embed)/)?(?:\d+|[A-Za-z0-9_]+))"
    )
    _TESTS = [
        {
            "url": "https://xxxbunker.com/10612459",
            "info_dict": {
                "id": "10612459",
                "title": (
                    "Pregnant Latina MILF Wants Another Baby - Homemade "
                    "Hotel Sex With Moodbo"
                ),
                "ext": "mp4",
                "duration": 639,
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://xxxbunker.com/player/10612459",
            "only_matching": True,
        },
    ]

    @classmethod
    def _match_id(cls, url):
        match = re.match(cls._VALID_URL, url)
        if not match:
            raise ExtractorError(f"Unsupported URL: {url}")
        return re.sub(r"^(?:player|embed)/", "", match.group("id"))

    def _real_extract(self, url):
        video_id = self._match_id(url)
        scene_url = f"https://xxxbunker.com/{video_id}"
        webpage = self._download_webpage(scene_url, video_id)
        video = _ld_video(webpage)

        player_url = None
        match = re.search(
            r'<iframe\b[^>]*\bid="player"[^>]*\bdata-src="([^"]+)"',
            webpage, re.I)
        if match:
            player_url = urljoin(scene_url, _html.unescape(match.group(1)))
        if not player_url:
            player_url = f"https://xxxbunker.com/player/{video_id}"

        player_page = self._download_webpage(
            player_url, video_id, note="Downloading player page")

        title = _clean_text(video.get("name"))
        if not title:
            title = self._og_search_title(webpage, default=None)
        if not title:
            title = self._html_extract_title(player_page, default=None)
        if not title:
            title = f"Video {video_id}"
        title = re.sub(r"\s*:\s*XXXBunker.*$", "", title, flags=re.I)

        formats = []
        seen = set()
        for match in re.finditer(
                r'<source\b[^>]*\bsrc="([^"]+)"', player_page, re.I):
            format_url = urllib.parse.urljoin(
                player_url, _html.unescape(match.group(1)))
            if not format_url.startswith(("http://", "https://")):
                continue
            if format_url in seen:
                continue
            seen.add(format_url)
            ext = determine_ext(format_url)
            if ext in {"unknown_video", "php", "html"}:
                ext = "mp4"
            formats.append({
                "url": format_url,
                "ext": ext,
                "format_id": "source" if len(seen) == 1 else f"source-{len(seen)}",
                "http_headers": {
                    "Referer": player_url,
                    "Origin": "https://xxxbunker.com",
                },
            })

        if not formats:
            raise ExtractorError(
                "No downloadable video sources found", expected=True)

        thumbs = video.get("thumbnailUrl")
        thumbnail = None
        if isinstance(thumbs, list) and thumbs:
            thumbnail = _clean_text(thumbs[0])
        elif isinstance(thumbs, str):
            thumbnail = _clean_text(thumbs)
        if thumbnail:
            thumbnail = urljoin(scene_url, thumbnail)

        tag_block = re.search(
            r'<div class="keywords">(.*?)</div>', webpage, re.S | re.I)
        tags = _dedupe(
            m.group(1) for m in re.finditer(
                r"<a\b[^>]*>(.*?)</a>", tag_block.group(1) if tag_block else "",
                re.S | re.I))

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": scene_url,
        }
        if thumbnail:
            info["thumbnail"] = thumbnail
        duration = _parse_duration(video.get("duration"))
        if duration:
            info["duration"] = duration
        description = _clean_text(video.get("description"))
        if description:
            info["description"] = description
        if tags:
            info["tags"] = tags
        return info

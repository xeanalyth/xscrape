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
from urllib.parse import unquote, urlsplit

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    parse_duration,
    unified_timestamp,
)

__all__ = ["ManysexIE", "TpornIE"]

MEDIA_EXT_RE = re.compile(
    r"(?i)\.(?:mp4|m4v|webm|mov|mkv|flv|ts|m3u8)(?:$|\?)")

# Manysex obfuscates its media paths with a base164 variant of base64: the
# alphabet swaps ``+``/``/`` for ``.``/``,``, uses Cyrillic homoglyphs for
# A/B/C/E/M and treats ``~`` (index 64) as the padding sentinel.
_BASE164_ALPHABET = (
    "АВСDЕFGHIJKLМNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789.,~"
)


def _base164_decode(value):
    """Decode a Manysex ``video_url`` into a relative media path."""
    if not isinstance(value, str) or not value:
        return None
    cleaned = re.sub(r"[^АВСЕМA-Za-z0-9.,~]", "", value)

    def index(position):
        return (_BASE164_ALPHABET.find(cleaned[position])
                if position < len(cleaned) else 0)

    decoded = bytearray()
    position = 0
    while position < len(cleaned):
        first, second, third, fourth = (
            index(position), index(position + 1),
            index(position + 2), index(position + 3))
        position += 4
        decoded.append((first << 2 | second >> 4) & 0xFF)
        if third != 64:
            decoded.append(((15 & second) << 4 | third >> 2) & 0xFF)
        if fourth != 64:
            decoded.append(((3 & third) << 6 | fourth) & 0xFF)
    return unquote(decoded.decode("latin-1")) or None


def _manysex_host(url, default="manysex.tube"):
    host = (urlsplit(url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host if host in {"manysex.com", "manysex.tube"} else default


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


class ManysexIE(InfoExtractor):
    """Extractor for Manysex embed and video pages.

    TPorn and other aggregators embed ``videomanysex.com``/``manysex.tube``
    players. The embed page itself only loads the player with JavaScript; the
    metadata and media paths come from two JSON endpoints.
    """

    IE_NAME = "Manysex"
    _VALID_URL = (
        r"https?://(?:www\.)?(?:manysex\.(?:tube|com)|videomanysex\.com)/"
        r"(?:embed|video)/(?P<id>\d+)"
    )
    _TESTS = [{
        "url": "https://manysex.tube/embed/3197053/?promo=33991",
        "info_dict": {
            "id": "3197053",
            "title": (
                "Blonde Small Tits Russian Teen Pepe Takes Big Dick Hard Anal "
                "Sex From Timo Hardy (18+)"),
            "ext": "mp4",
            "age_limit": 18,
        },
        "params": {"skip_download": True},
    }]

    def _video_metadata(self, host, video_id):
        number = int(video_id)
        grouped = (
            f"{number // 10 ** 6 * 10 ** 6}/"
            f"{number // 1000 * 1000}/{video_id}")
        return self._download_json(
            f"https://{host}/api/json/video/86400/{grouped}.json", video_id,
            note="Downloading video metadata")

    def _media_files(self, host, video_id):
        return self._download_json(
            f"https://{host}/api/videofile.php",
            video_id, note="Downloading media paths",
            query={"video_id": video_id, "lifetime": "86400000"})

    def _formats(self, files, host, video_id, referer):
        formats = []
        seen = set()
        for entry in files if isinstance(files, list) else []:
            if not isinstance(entry, dict):
                continue
            path = _base164_decode(entry.get("video_url"))
            if not path:
                continue
            if path.startswith("//"):
                path = f"https:{path}"
            elif path.startswith("/"):
                path = f"https://{host}{path}"
            elif not path.startswith("http"):
                path = f"https://{host}/{path}"
            if path in seen:
                continue
            seen.add(path)

            height = int_or_none(self._search_regex(
                r"[?&]d=(\d+)", path, "height", default=None))
            separator = "&" if "?" in path else "?"
            hls_formats = self._extract_m3u8_formats(
                f"{path}{separator}f=video.m3u8", video_id, "mp4",
                m3u8_id="hls", headers={"Referer": referer}, fatal=False)
            for fmt in hls_formats:
                fmt.setdefault("http_headers", {})["Referer"] = referer
            if hls_formats:
                formats.extend(hls_formats)
                continue
            formats.append({
                "format_id": f"mp4-{height or 'auto'}",
                "url": path,
                "ext": "mp4",
                "height": height,
                "http_headers": {"Referer": referer},
            })
        return formats

    def _real_extract(self, url):
        video_id = self._match_id(url)
        host = _manysex_host(url)
        data = self._video_metadata(host, video_id)
        video = data.get("video") if isinstance(data, dict) else None
        if not isinstance(video, dict):
            raise ExtractorError(
                "Manysex returned no video metadata", expected=True)

        formats = self._formats(
            self._media_files(host, video_id), host, video_id,
            "https://manysex.tube/")
        if not formats:
            raise ExtractorError(
                "Manysex returned no playable formats", expected=True)

        models = video.get("models")
        cast = [
            item.get("title") for item in models.values()
            if isinstance(item, dict) and item.get("title")
        ] if isinstance(models, dict) else []
        tag_map = video.get("tags")
        tags = [
            item.get("title") for item in tag_map.values()
            if isinstance(item, dict) and item.get("title")
        ] if isinstance(tag_map, dict) else []
        for category in video.get("categories") or []:
            if isinstance(category, dict) and category.get("title"):
                tags.append(category["title"])

        user = video.get("user") if isinstance(video.get("user"), dict) else {}
        channel = video.get("channel")
        info = {
            "id": video_id,
            "title": _clean_text(video.get("title")) or f"Video {video_id}",
            "description": _clean_text(video.get("description")),
            "duration": parse_duration(video.get("duration")),
            "timestamp": unified_timestamp(video.get("post_date")),
            "thumbnail": video.get("thumb") or video.get("thumbsrc"),
            "uploader": _clean_text(user.get("username")),
            "channel": (_clean_text(channel.get("title"))
                        if isinstance(channel, dict) else None),
            "cast": cast,
            "tags": tags,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
        }
        return {key: value for key, value in info.items()
                if value not in (None, "", [], {})}

"""Local yt-dlp extractor for drtuber.com.

The bundled extractor requests ``/player_config_json/`` without the player's
``Accept`` header.  DrTuber then returns an empty list, so the bundled
extractor fails with ``list indices must be integers or slices, not str``.
This plugin takes over for drtuber.com and sends the required header.

It also reads the current metadata blocks (channel/user, pornstars,
categories and tags) and exposes all available MP4 qualities, including 4K.
"""

from __future__ import annotations

import html
import re

from yt_dlp.extractor.drtuber import DrTuberIE as _BuiltinDrTuberIE
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    parse_duration,
    str_or_none,
    url_or_none,
    urljoin,
)

__all__ = ["DrTuberIE"]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_JSON_ACCEPT = "application/json, text/javascript, */*; q=0.01"
_QUALITY_HEIGHTS = {"lq": 320, "hq": 720, "4k": 2160}


def _clean_text(value):
    text = re.sub(r"(?is)<br\s*/?>", "\n", value or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+([,.;:!?])", r"\1", html.unescape(text))
    return " ".join(text.split())


def _attr(tag, name):
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag or "",
        re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _anchors(block):
    for match in re.finditer(r"<a\b([^>]*)>(.*?)</a>", block or "", re.S | re.I):
        attrs = match.group(1)
        href = _attr(attrs, "href") or ""
        if href:
            yield href, _clean_text(match.group(2)), attrs


def _dedupe(values):
    seen = set()
    result = []
    for value in values:
        text = _clean_text(value)
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def _categories_block(webpage):
    match = re.search(
        r'<div[^>]+class="[^"]*\bcategories_list\b[^"]*"[^>]*>(.*?)</div>',
        webpage, re.S | re.I)
    return html.unescape(match.group(1)) if match else ""


def _scene_links(webpage):
    """Return (performers, channel, uploader, category_names, tag_names)."""
    performers = []
    channel = uploader = None
    categories = []
    tags = []
    for href, text, _attrs in _anchors(_categories_block(webpage)):
        absolute = urljoin("https://www.drtuber.com/", href)
        if not absolute:
            continue
        if "/pornstar/" in href and text:
            performers.append({"name": text, "url": absolute})
        elif "/channel/" in href and text:
            name = re.sub(r"(?i)^\s*submitted\s+by\s+", "", text).strip()
            if name:
                channel = {"name": name, "url": absolute}
        elif "/user/" in href and text:
            name = re.sub(r"(?i)^\s*submitted\s+by\s+", "", text).strip()
            if name:
                uploader = {"name": name, "url": absolute}
        elif text:
            path = href.split("?", 1)[0]
            if path in ("/hd", "/4k", "/3d"):
                categories.append(text)
            elif path.startswith("/categories/"):
                if path != "/categories/pornstar":
                    categories.append(text)
            elif path.startswith("/tags/"):
                tags.append(text)
    return (
        performers, channel, uploader,
        _dedupe(categories), _dedupe(tags))


class DrTuberIE(_BuiltinDrTuberIE, plugin_name="local"):
    _VALID_URL = r"""(?x)
        https?://(?:(?:www|m)\.)?drtuber\.com/
        (?:video|embed)/(?P<id>\d+)(?:/(?P<display_id>[\w-]+))?
    """
    _TESTS = [{
        "url": (
            "https://www.drtuber.com/video/9307190/"
            "brazzers-kendra-sunderland-kayley-gunner-fight"),
        "info_dict": {
            "id": "9307190",
            "ext": "mp4",
            "title": "BRAZZERS - Kendra Sunderland Kayley Gunner Fight",
            "duration": 600,
            "age_limit": 18,
            "uploader": "Brazzers",
            "channel": "Brazzers",
            "thumbnail": r"re:^https?://g\d+\.drtst\.com/media/videos/tmb/9307190/",
            "categories": ["Babe", "Big Cock", "Big Tits", "Blonde",
                           "Blowjob", "Doggystyle", "HD", "Threesome"],
            "cast": ["Kendra Sunderland", "Kayley Gunner"],
        },
        "params": {"skip_download": True},
    }, {
        "url": "https://www.drtuber.com/embed/9307190",
        "only_matching": True,
    }]

    def _player_formats(self, player, page_url):
        formats = []
        files = player.get("files")
        if not isinstance(files, dict):
            return formats
        for format_id, format_url in files.items():
            if not format_url:
                continue
            height = _QUALITY_HEIGHTS.get(str(format_id).casefold())
            fmt = {
                "url": format_url,
                "format_id": str(format_id),
                "ext": determine_ext(format_url, "mp4"),
                "http_headers": {
                    "Referer": page_url,
                    "User-Agent": _USER_AGENT,
                },
            }
            if height:
                fmt["height"] = height
                fmt["format_note"] = f"{height}p"
            formats.append(fmt)
        return formats

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group("id")
        display_id = mobj.groupdict().get("display_id")

        webpage = self._download_webpage(
            f"https://www.drtuber.com/video/{video_id}",
            video_id,
            note="Downloading video page",
            headers={"User-Agent": _USER_AGENT},
        )

        player = self._download_json(
            "https://www.drtuber.com/player_config_json/",
            video_id,
            note="Downloading player metadata",
            query={
                "vid": video_id,
                "aid": 0,
                "domain_id": 0,
                "embed": 0,
            },
            headers={
                "Accept": _JSON_ACCEPT,
                "Referer": f"https://www.drtuber.com/video/{video_id}",
                "User-Agent": _USER_AGENT,
            },
        )
        if not isinstance(player, dict) or not player:
            raise ExtractorError(
                "DrTuber player metadata is empty; the Accept header or "
                "player endpoint may have changed", expected=True)

        page_url = url_or_none(player.get("url")) or url
        formats = self._player_formats(player, page_url)
        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True)

        title = _clean_text(player.get("title"))
        if not title:
            title = _clean_text(self._html_search_regex(
                r'<h1[^>]+class="[^"]*\btitle\b[^"]*"[^>]*>(.*?)</h1>',
                webpage, "title", default=None))
        if not title:
            title = self._og_search_title(webpage, default=None)
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        thumbnail = url_or_none(player.get("poster"))
        if not thumbnail:
            thumbnail = self._og_search_thumbnail(webpage, default=None)

        duration = int_or_none(player.get("duration"))
        if duration is None:
            duration = parse_duration(player.get("duration_format"))

        performers, channel, uploader, categories, tags = _scene_links(webpage)
        cast = _dedupe(person["name"] for person in performers)

        info = {
            "id": video_id,
            "display_id": display_id or str_or_none(
                str_or_none(player.get("url")).rstrip("/").split("/")[-1]
                if player.get("url") else None),
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": page_url,
            "thumbnail": thumbnail,
            "duration": duration,
            "categories": categories,
            "tags": categories + [tag for tag in tags if tag not in categories],
            "cast": cast,
        }
        if channel:
            info["channel"] = channel["name"]
            info["channel_url"] = channel["url"]
            info["uploader"] = channel["name"]
            info["uploader_url"] = channel["url"]
        elif uploader:
            info["uploader"] = uploader["name"]
            info["uploader_url"] = uploader["url"]
        return info

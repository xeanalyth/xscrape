"""yt-dlp extractor plugin for definebabe.com.

DefineBabe uses Playerjs with a comma-separated ``file`` list.  A typical
config looks like::

    new Playerjs({
        id: "DF_player",
        file: "[720p]//www.definebabe.com/player/get_video.php?q=720p,"
              "[480p]//www.definebabe.com/player/get_video.php?q=480p",
        ...
    });

The ``get_video.php?q=`` URLs answer with a 302 to a short-lived MP4 on
``video.definebabe.com``.  The plugin keeps those URLs as the format URLs (so
yt-dlp follows the redirect at download time) and supplies the video page as
the Referer.

Install from this folder::

    mkdir -p ~/.config/yt-dlp/plugins/definebabe
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/definebabe/yt_dlp_plugins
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
    int_or_none,
    unified_timestamp,
    urljoin,
)

__all__ = ["DefineBabeIE"]

_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _absolute_url(value, base="https://www.definebabe.com/"):
    value = html.unescape(str(value or "")).strip()
    if not value:
        return None
    if value.startswith("//"):
        value = "https:" + value
    return urljoin(base, value)


def _parse_duration(value):
    text = str(value or "").strip()
    if not text:
        return None
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total
    match = re.search(r"(?:(\d+)h\s*)?(?:(\d+)m\s*)?(?:(\d+)s)?", text)
    if match and any(match.groups()):
        hours, minutes, seconds = (int(part or 0) for part in match.groups())
        return hours * 3600 + minutes * 60 + seconds
    return None


def _split_names(value):
    names = []
    for item in str(value or "").split(","):
        name = item.strip()
        if name and name not in names:
            names.append(name)
    return names


def _format_height(value):
    match = re.search(r"(\d{3,4})p", str(value or ""), re.IGNORECASE)
    return int_or_none(match.group(1)) if match else None


class DefineBabeIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?definebabe\.com/video/"
        r"(?P<id>[a-z0-9]+)/(?P<display_id>[^/?#]+)/?(?:[?#].*)?$"
    )
    _TESTS = [{
        "url": (
            "https://www.definebabe.com/video/2us2/"
            "Naughty-Blonde-Girl-Miley-Miles-Gets-Fucked-With-Her-Red-"
            "Stockings-On/"
        ),
        "info_dict": {
            "id": "2us2",
            "ext": "mp4",
            "title": (
                "Naughty blonde girl Miley Miles gets fucked with her red "
                "stockings on"
            ),
            "duration": 2694,
            "age_limit": 18,
            "thumbnail": r"re:^https?://s3\.definebabe\.com/t/",
            "uploader": "MYLF",
            "cast": ["miley miles"],
            "tags": [
                "blowjob", "doggystyle", "cowgirl", "reverse cowgirl",
                "missionary", "natural tits", "cumshot", "blonde", "facial",
                "masturbation", "fingering", "pov",
            ],
        },
        "params": {"skip_download": True},
    }]

    def _player_file(self, webpage):
        config = self._search_regex(
            r"new\s+Playerjs\s*\(\s*\{(?P<config>.*?)\}\s*\)",
            webpage, "Playerjs config", default=None, flags=re.S)
        if not config:
            return None
        return self._search_regex(
            r"\bfile\s*:\s*([\"'])(?P<file>.+?)\1",
            config, "Playerjs file list", default=None, flags=re.S,
            group="file")

    def _formats_from_playerjs(self, file_value, referer):
        formats = []
        seen = set()
        for match in re.finditer(
                r"(?:\[([^\]]+)\])?\s*((?:https?:)?//[^,\s\"']+)",
                file_value or ""):
            label = (match.group(1) or "").strip()
            url = _absolute_url(match.group(2))
            if not url or url in seen:
                continue
            seen.add(url)

            height = _format_height(label) or _format_height(url)
            format_id = label or (f"{height}p" if height else
                                  f"format-{len(formats)}")
            path = urllib.parse.urlsplit(url).path
            ext = determine_ext(path) or "mp4"
            if ext == "php":
                ext = "mp4"

            fmt = {
                "url": url,
                "format_id": format_id,
                "format_note": label or None,
                "ext": ext,
                "http_headers": {"Referer": referer},
            }
            if height:
                fmt["height"] = height
                fmt["preference"] = height
            formats.append(fmt)
        return formats

    def _fallback_formats(self, webpage, referer):
        formats = []
        seen = set()
        for match in re.finditer(
                r"<(?:source|video)\b[^>]*\bsrc=([\"'])(?P<url>[^\"']+)\1",
                webpage, re.IGNORECASE):
            url = _absolute_url(match.group("url"))
            if not url or url in seen:
                continue
            seen.add(url)
            formats.append({
                "url": url,
                "format_id": f"format-{len(formats)}",
                "ext": determine_ext(url.split("?")[0]) or "mp4",
                "http_headers": {"Referer": referer},
            })
        return formats

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group("id")
        display_id = mobj.group("display_id")

        webpage = self._download_webpage(
            url, video_id, note="Downloading video page",
            headers={"User-Agent": _USER_AGENT})

        title = (
            self._og_search_title(webpage, default=None)
            or self._html_extract_title(webpage, default=None))
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        formats = self._formats_from_playerjs(
            self._player_file(webpage), url)
        if not formats:
            formats = self._fallback_formats(webpage, url)
        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True)

        uploader = self._html_search_regex(
            r"<b[^>]*>\s*Paysite\s*:\s*</b>\s*"
            r"<a[^>]+href=([\"'])(?P<href>[^\"']+)\1[^>]*>(?P<name>.*?)</a>",
            webpage, "paysite", default=None, group="name", flags=re.S)
        uploader_href = self._html_search_regex(
            r"<b[^>]*>\s*Paysite\s*:\s*</b>\s*"
            r"<a[^>]+href=([\"'])(?P<href>[^\"']+)\1",
            webpage, "paysite url", default=None, group="href")
        uploader = html.unescape(
            re.sub(r"<[^>]+>", "", uploader or "")).strip() or None

        cast = _split_names(self._og_search_property(
            "video:actor", webpage, default=None))
        if not cast:
            cast = [
                html.unescape(re.sub(r"<[^>]+>", "", name)).strip()
                for name in re.findall(
                    r'<a[^>]+href="/models/[^"]+"[^>]*>(.*?)</a>',
                    webpage, re.S)
            ]
            cast = [name for name in cast if name]

        release_date = self._og_search_property(
            "video:release_date", webpage, default=None)
        timestamp = unified_timestamp(release_date)
        upload_date = None
        if timestamp is not None:
            upload_date = datetime.datetime.fromtimestamp(
                timestamp, datetime.timezone.utc).strftime("%Y%m%d")

        info = {
            "id": video_id,
            "display_id": display_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
            "thumbnail": _absolute_url(
                self._og_search_thumbnail(webpage, default=None)),
            "description": self._og_search_description(webpage, default=None),
            "duration": _parse_duration(self._og_search_property(
                "video:duration", webpage, default=None)),
            "upload_date": upload_date,
            "timestamp": timestamp,
            "cast": cast,
            "tags": _split_names(self._og_search_property(
                "video:tag", webpage, default=None)),
        }
        if uploader:
            info["uploader"] = uploader
        if uploader_href:
            info["uploader_url"] = _absolute_url(uploader_href)
        return info

"""yt-dlp extractor plugin for megatube.xxx.

MegaTube is a KVS site with a custom theme. The watch page embeds the HD and
SD file URLs on the ``#mt-video`` element as ``data-hd`` and ``data-sd``
attributes. Those ``/get_file/...`` URLs redirect to short-lived CDN links, so
the plugin hands them to yt-dlp with the page URL as the Referer.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/megatube
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/megatube/yt_dlp_plugins
"""

from __future__ import annotations

import html
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["MegaTubeIE"]

BASE = "https://www.megatube.xxx/"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _clean(value):
    return re.sub(r"\s+", " ", html.unescape(str(value or ""))).strip()


def _strip_tags(value):
    return _clean(re.sub(r"<[^>]+>", " ", str(value or "")))


def _attr(tag, name):
    match = re.search(
        r"(?<![\w-])%s\s*=\s*([\"'])(.*?)\1" % re.escape(name),
        tag or "",
        re.S | re.I,
    )
    return html.unescape(match.group(2)).strip() if match else None


def _parse_duration(value):
    text = _strip_tags(value)
    if not text:
        return None

    compact = re.search(
        r"(?:(\d+)\s*h:)?(\d+)\s*m:\s*(\d+)\s*s", text, re.I)
    if compact:
        hours, minutes, seconds = compact.groups()
        return int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds)

    total = 0
    for match in re.finditer(
            r"(\d+)\s*(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b",
            text, re.I):
        amount = int(match.group(1))
        unit = match.group(2).casefold()
        if unit.startswith("h"):
            total += amount * 3600
        elif unit.startswith("m"):
            total += amount * 60
        else:
            total += amount
    if total:
        return total

    clock = re.search(r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?\b", text)
    if clock:
        first, second, third = clock.groups()
        if third is not None:
            return int(first) * 3600 + int(second) * 60 + int(third)
        return int(first) * 60 + int(second)
    return None


def _player_attrs(webpage):
    tag = re.search(
        r'<div\b[^>]*\bid\s*=\s*["\']mt-video["\'][^>]*>',
        webpage or "",
        re.S | re.I,
    )
    if not tag:
        return None
    raw = tag.group(0)
    return {
        "hd": _attr(raw, "data-hd"),
        "sd": _attr(raw, "data-sd"),
        "sd_label": _attr(raw, "data-sd-label"),
        "brand": _attr(raw, "data-brand"),
    }


def _resolution_for(webpage, target_url):
    target_path = urllib.parse.urlsplit(target_url).path
    for href, text in re.findall(
            r'<a\b[^>]*href\s*=\s*["\']([^"\']+)["\'][^>]*>(.*?)</a>',
            webpage or "",
            re.S | re.I):
        href = html.unescape(href)
        if target_path and target_path not in urllib.parse.urlsplit(
                urljoin(BASE, href)).path:
            continue
        match = re.search(r"(\d{2,4})\s*x\s*(\d{2,4})", _strip_tags(text))
        if match:
            return int(match.group(1)), int(match.group(2))
    return None, None


class MegaTubeIE(InfoExtractor):
    IE_NAME = "megatube"
    _VALID_URL = (
        r"https?://(?:www\.)?megatube\.xxx/videos/(?P<id>\d+)(?:/|$)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.megatube.xxx/videos/115817/"
                "hard-fuck-for-petite-autumn-briggs-and-orgasm/"
            ),
            "info_dict": {
                "id": "115817",
                "ext": "mp4",
                "title": "Hard fuck for Petite Autumn Briggs and orgasm",
                "duration": 1775,
                "age_limit": 18,
                "uploader": "Bangbros",
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://www.megatube.xxx/videos/115817/embed/",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(
            url,
            video_id,
            note="Downloading MegaTube page",
            headers={
                "User-Agent": USER_AGENT,
                "Referer": BASE,
            },
        )

        attrs = _player_attrs(webpage)
        if not attrs or not (attrs.get("hd") or attrs.get("sd")):
            raise ExtractorError(
                "Unable to extract MegaTube player URLs", expected=True)

        formats = []
        seen = set()
        for format_id, key in (("hd", "hd"), ("sd", "sd")):
            raw_url = (attrs.get(key) or "").strip()
            if not raw_url or raw_url.startswith("#"):
                continue
            format_url = urljoin(BASE, html.unescape(raw_url))
            if format_url in seen:
                continue
            seen.add(format_url)
            width, height = _resolution_for(webpage, format_url)
            if not height and key == "sd":
                label = re.match(
                    r"^(\d+)p$", (attrs.get("sd_label") or "").strip(), re.I)
                if label:
                    height = int(label.group(1))
            if not height and key == "hd":
                height = 720
            if not width and height:
                width = int(round(height * 16 / 9 / 2.0) * 2)
            fmt = {
                "url": format_url,
                "ext": determine_ext(format_url, default_ext="mp4"),
                "format_id": format_id,
                "http_headers": {"Referer": url},
            }
            if width and height:
                fmt["width"] = width
                fmt["height"] = height
            formats.append(fmt)

        if not formats:
            raise ExtractorError(
                "No downloadable MegaTube video files found", expected=True)

        title = ""
        heading = re.search(
            r'<div class="headline-breadcrumbs[^"]*"[^>]*>\s*'
            r"<h1[^>]*>(.*?)</h1>",
            webpage,
            re.S | re.I,
        )
        if heading:
            title = _strip_tags(heading.group(1))
        if not title:
            title = _clean(self._og_search_title(webpage, default=""))
        if not title:
            title = self._html_search_regex(
                r"<title>(.*?)</title>", webpage, "title", default="")
            title = re.sub(r"\s*[\(\[].*$", "", title).strip()
        if not title:
            title = "Video %s" % video_id

        description = ""
        desc_match = re.search(
            r'<div class="item">\s*Description:\s*<em>(.*?)</em>',
            webpage,
            re.S | re.I,
        )
        if desc_match:
            description = _strip_tags(desc_match.group(1))
        if not description:
            description = _strip_tags(
                self._og_search_description(webpage, default=""))
            description = re.sub(r"^[^\w]+", "", description).strip()

        thumbnail = self._og_search_thumbnail(webpage, default=None)
        if not thumbnail:
            preload = re.search(
                r'<link\b[^>]*rel\s*=\s*["\']preload["\'][^>]*'
                r'as\s*=\s*["\']image["\'][^>]*href\s*=\s*["\']([^"\']+)',
                webpage,
                re.I,
            )
            if preload:
                thumbnail = urljoin(BASE, html.unescape(preload.group(1)))

        duration_match = re.search(
            r"Duration:\s*<em>(.*?)</em>", webpage, re.S | re.I)
        duration = (_parse_duration(duration_match.group(1))
                    if duration_match else None)

        info = {
            "id": video_id,
            "title": title,
            "description": description or None,
            "thumbnail": thumbnail,
            "duration": duration,
            "uploader": (attrs.get("brand") or "").strip() or None,
            "age_limit": 18,
            "webpage_url": url,
            "formats": formats,
        }
        return {key: value for key, value in info.items() if value is not None}

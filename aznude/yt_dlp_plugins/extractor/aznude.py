"""yt-dlp extractor plugin for aznude.com.

Aznude exposes three progressive MP4 variants of the same scene
(``-lo.mp4``, ``-hi.mp4`` and ``-hd.mp4``) plus an HLS playlist.  The stock
generic extractor treats every MP4 as a separate video entry, which produces
three unrelated results for one page.

This plugin returns a single video with the three MP4 qualities as formats and
uses the page's OpenGraph metadata for the title, description and thumbnail.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/aznude
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/aznude/yt_dlp_plugins
"""

from __future__ import annotations

import html
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    int_or_none,
    str_or_none,
)

__all__ = ["AznudeIE"]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

_QUALITIES = {
    "lo": ("LQ", 0),
    "hi": ("HQ", 1),
    "hd": ("HD", 2),
}

_SOURCE_RE = re.compile(
    r"file\s*:\s*[\"'](?P<url>https?://[^\"']+\.mp4)[\"']"
    r"(?:[^{}]*?label\s*:\s*[\"'](?P<label>[^\"']+)[\"'])?",
    re.I,
)
_MP4_RE = re.compile(
    r"https?://[^\"'\s<>]+?-(?P<quality>lo|hi|hd)\.mp4", re.I
)
_CANONICAL_RE = re.compile(
    r"https?://(?:www\.)?aznude\.com/azncdn/(?P<path>.+?)/"
    r"(?P<id>[0-9a-f]{32})-(?:lo|hi|hd)\.html",
    re.I,
)


def _canonical_url(webpage):
    for match in re.finditer(r"<link\b[^>]*>", webpage, re.I):
        tag = match.group(0)
        if not re.search(r"rel=[\"']canonical[\"']", tag, re.I):
            continue
        href = re.search(r"href=[\"']([^\"']+)", tag, re.I)
        if href:
            return html.unescape(href.group(1))
    return None


def _clean_title(value):
    title = html.unescape(re.sub(r"<[^>]+>", "", str(value or ""))).strip()
    return re.sub(
        r"\s*[-\u2013|]\s*AZNude(?:\.com)?\s*$", "", title, flags=re.I
    )


def _description_duration(value):
    """Parse "1 minute and 9 seconds" style durations from the description."""
    text = str(value or "")
    match = re.search(
        r"\(([^)]*(?:hour|minute|second)[^)]*)\)", text, re.I
    )
    if not match:
        return None
    total = 0
    for amount, unit in re.findall(
        r"(\d+)\s*(hour|minute|second)s?", match.group(1), re.I
    ):
        factor = {"hour": 3600, "minute": 60, "second": 1}[unit.lower()]
        total += int(amount) * factor
    return total or None


def _quality_from_url(value):
    match = re.search(r"-(lo|hi|hd)\.mp4", str(value or ""), re.I)
    return match.group(1).lower() if match else None


def _formats(webpage, page_url, path=None, video_id=None):
    entries = {}

    # The player setup lists each file with a human-readable label.
    for match in _SOURCE_RE.finditer(webpage):
        format_url = html.unescape(match.group("url"))
        quality = _quality_from_url(format_url)
        if not quality:
            continue
        label = (match.group("label") or "").strip()
        entries.setdefault(
            format_url,
            {
                "quality": quality,
                "label": label or _QUALITIES[quality][0],
            },
        )

    # Fall back to the known -lo/-hi/-hd pattern if the player block changed.
    if not entries and path and video_id:
        for quality in _QUALITIES:
            format_url = (
                f"https://cdn2.aznude.com/{path}/{video_id}-{quality}.mp4"
            )
            entries[format_url] = {
                "quality": quality,
                "label": _QUALITIES[quality][0],
            }

    formats = []
    for format_url, entry in entries.items():
        quality = entry["quality"]
        label, preference = _QUALITIES[quality]
        formats.append(
            {
                "url": format_url,
                "ext": "mp4",
                "format_id": quality,
                "format_note": entry["label"] or label,
                "preference": preference,
                "http_headers": {
                    "User-Agent": _USER_AGENT,
                    "Referer": page_url,
                },
            }
        )

    formats.sort(key=lambda item: item["preference"])
    return formats


class AznudeIE(InfoExtractor):
    _VALID_URL = r"""(?x)
        https?://(?:www\.)?aznude\.com/
        (?:
            azncdn/(?P<path>.+?)/(?P<id>[0-9a-f]{32})-(?:lo|hi|hd)\.html
            |
            embed/(?P<embed_id>[0-9a-f]{32})-(?:lo|hi|hd)\.html
        )
    """

    _TESTS = [
        {
            "url": (
                "https://www.aznude.com/azncdn/"
                "2fb55500d4ad413cad49f98ad2e7e244/"
                "2fb55500d4ad413cad49f98ad2e7e244-hd.html"
            ),
            "info_dict": {
                "id": "2fb55500d4ad413cad49f98ad2e7e244",
                "ext": "mp4",
                "title": (
                    "Sara Boustany, Kristina Bogic Lesbian, Butt Scene in "
                    "The Body"
                ),
                "duration": 69,
                "age_limit": 18,
                "thumbnail": (
                    "https://cdn2.aznude.com/"
                    "2fb55500d4ad413cad49f98ad2e7e244/"
                    "2fb55500d4ad413cad49f98ad2e7e244-gigantic-4.jpg"
                ),
            },
            "params": {"skip_download": True},
        },
        {
            "url": (
                "https://aznude.com/azncdn/"
                "2fb55500d4ad413cad49f98ad2e7e244/"
                "2fb55500d4ad413cad49f98ad2e7e244-hd.html"
            ),
            "only_matching": True,
        },
        {
            "url": (
                "https://www.aznude.com/embed/"
                "2fb55500d4ad413cad49f98ad2e7e244-hd.html"
            ),
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group("id") or mobj.group("embed_id")

        webpage = self._download_webpage(
            url,
            video_id,
            note="Downloading video page",
            headers={"User-Agent": _USER_AGENT},
        )
        page_url = (
            _canonical_url(webpage)
            or self._og_search_url(webpage, default=None)
            or url
        )

        path = mobj.group("path")
        canonical = _CANONICAL_RE.search(page_url)
        if canonical:
            path = canonical.group("path")
            video_id = canonical.group("id") or video_id

        title = _clean_title(
            self._og_search_title(webpage, default=None)
            or self._html_extract_title(webpage, default=None)
        )
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        formats = _formats(webpage, page_url, path, video_id)
        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True
            )

        description = self._og_search_description(webpage, default=None)
        view_count = self._search_regex(
            r'class=["\']single-video-views-upload["\']>.*?<span>'
            r"([\d,]+)\s+Views?</span>",
            webpage,
            "view count",
            default=None,
            flags=re.I | re.S,
        )

        return {
            "id": str(video_id),
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": page_url,
            "thumbnail": self._og_search_thumbnail(webpage, default=None),
            "description": description,
            "duration": _description_duration(description),
            "view_count": int_or_none(
                (str_or_none(view_count) or "").replace(",", "")
            ),
        }

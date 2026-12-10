"""yt-dlp extractor plugin for the AnalVids family.

Handles ``analvids.com``, ``pissvids.com`` and ``bustyworld.com``. The pages
are server-rendered and expose direct MP4 sources on the HTML5 player, one per
resolution, plus the title, date, duration, poster and studio.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/analvids
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/analvids/yt_dlp_plugins
"""

from __future__ import annotations

import html
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    clean_html,
    int_or_none,
    parse_duration,
    urljoin,
)

__all__ = ["AnalVidsIE"]

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

_FEATURING_RE = re.compile(
    r'<span[^>]*class="[^"]*watch__featuring_models[^"]*"[^>]*>.*?</span>',
    re.I | re.S,
)
_TITLE_RE = re.compile(
    r'<h1[^>]*class="[^"]*watch__title[^"]*"[^>]*>(.*?)</h1>', re.I | re.S)
_DETAILS_RE = re.compile(
    r'<div[^>]*class="[^"]*text-mob-more[^"]*"[^>]*>(.*?)</div>',
    re.I | re.S,
)
_STUDIO_RE = re.compile(
    r'<a[^>]*href="[^"]*/studios/[^"]*"[^>]*>(.*?)</a>', re.I | re.S)
_DATE_RE = re.compile(
    r'<i[^>]*class="[^"]*bi-calendar3[^"]*"[^>]*>\s*(\d{4}-\d{2}-\d{2})',
    re.I,
)
_DURATION_RE = re.compile(r'\bdata-duration="([^"]+)"', re.I)
_POSTER_RE = re.compile(r'\bdata-poster="([^"]+)"', re.I)
_SOURCE_RE = re.compile(r"<source\b[^>]*>", re.I | re.S)


def _attr(tag, name):
    match = re.search(
        r'\b%s\s*=\s*(["\'])(.*?)\1' % re.escape(name), tag, re.I | re.S)
    return html.unescape(match.group(2)).strip() if match else None


def _strip_tags(value):
    return clean_html(html.unescape(value or "")).strip()


def _text_between(pattern, webpage, default=None):
    match = pattern.search(webpage)
    return _strip_tags(match.group(1)) if match else default


def _title(webpage):
    cleaned = _FEATURING_RE.sub("", webpage)
    return _text_between(_TITLE_RE, cleaned)


def _formats(webpage, page_url):
    formats = []
    seen = set()
    for match in _SOURCE_RE.finditer(webpage):
        tag = match.group(0)
        url = _attr(tag, "src")
        if not url:
            continue
        url = urljoin(page_url, url)
        if url in seen:
            continue
        seen.add(url)
        height = int_or_none(_attr(tag, "size"))
        formats.append({
            "url": url,
            "format_id": f"mp4-{height}" if height else "mp4",
            "ext": "mp4",
            "height": height,
            "http_headers": {"Referer": page_url},
        })
    return formats


class AnalVidsIE(InfoExtractor):
    _VALID_URL = r"""(?x)
        https?://(?:www\.)?
        (?P<host>analvids|pissvids|bustyworld)\.com/
        watch/(?P<id>\d+)(?:/(?P<display_id>[^/?#]+))?
    """

    _TESTS = [{
        "url": (
            "https://www.analvids.com/watch/5608727/"
            "salacious_shalina_devine_initiates_an_ffm_threesome_with_her_"
            "cute_cleaner_and_handyman_gp3561"
        ),
        "info_dict": {
            "id": "5608727",
            "ext": "mp4",
            "title": (
                "Salacious Shalina Devine Initiates An FFM Threesome With Her "
                "Cute Cleaner And Handyman"
            ),
            "description": "md5:00000000000000000000000000000000",
            "upload_date": "20261210",
            "duration": 3471,
            "uploader": "Porn World",
            "age_limit": 18,
        },
        "params": {"skip_download": True},
    }]

    def _real_extract(self, url):
        match = self._match_valid_url(url)
        video_id = match.group("id")
        display_id = match.group("display_id")

        webpage = self._download_webpage(
            url, video_id, headers=_HEADERS, note="Downloading scene page")

        title = _title(webpage)
        if not title:
            raise ExtractorError("Could not find the scene title", expected=True)

        formats = _formats(webpage, url)
        if not formats:
            raise ExtractorError("Could not find any video sources", expected=True)

        details = _text_between(_DETAILS_RE, webpage)
        if details and details.casefold() == title.casefold():
            details = None

        date = None
        date_match = _DATE_RE.search(webpage)
        if date_match:
            date = date_match.group(1).replace("-", "")

        thumbnail = None
        poster = _POSTER_RE.search(webpage)
        if poster:
            thumbnail = urljoin(url, html.unescape(poster.group(1)))

        studio = _text_between(_STUDIO_RE, webpage)

        return {
            "id": video_id,
            "display_id": display_id,
            "title": title,
            "description": details,
            "thumbnail": thumbnail,
            "upload_date": date,
            "duration": parse_duration(
                _DURATION_RE.search(webpage).group(1)
                if _DURATION_RE.search(webpage) else None),
            "uploader": studio,
            "formats": formats,
            "age_limit": 18,
        }

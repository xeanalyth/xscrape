"""yt-dlp extractor plugin for hotntubes.com.

Hotntubes scene pages expose a direct MP4 in their Playerjs setup (and a HLS
manifest that the CDN answered with HTTP 403 for non-browser requests at the
time of writing).  The page's own ``/too/`` card links redirect to the
canonical ``/to/<id>-<slug>.html`` page.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/hotntubes
    ln -s "$PWD/yt_dlp_plugins" \
        ~/.config/yt-dlp/plugins/hotntubes/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["HotNtubesIE"]

# The site serves an unrelated listing page to full modern browser user
# agents; a short plain UA returns the video page.
_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0)"


def _clean_text(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", _html.unescape(str(value))).strip() or None


def _attr(tag, name):
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1",
        tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _og(webpage, prop):
    for tag in re.findall(r"<meta\b[^>]*>", webpage or "", re.I | re.S):
        if (_attr(tag, "property") or _attr(tag, "name") or "").casefold() == prop.casefold():
            value = _attr(tag, "content")
            if value:
                return value
    return None


def _first_group(webpage, pattern):
    match = re.search(pattern, webpage or "", re.S | re.I)
    return _clean_text(match.group(1)) if match else None


def _page_title(webpage):
    title = _first_group(webpage, r"<h1\b[^>]*>(.*?)</h1>")
    if not title:
        title = _clean_text(_og(webpage, "og:title"))
    if not title:
        title = _first_group(webpage, r"<title>(.*?)</title>")
    if not title:
        return None
    return re.sub(r"(?i)\s*[-|]\s*hotntubes\.com\s*$", "", title).strip()


def _player_sources(webpage):
    """Return the MP4 URLs from the Playerjs ``file:`` block and media tags.

    The page's ``og:video:url`` points at a placeholder path on the site that
    redirects to the homepage, so it is not used as a media source.
    """
    sources = []
    for block in re.findall(
            r"file\s*:\s*([\"'])(.*?)\1\s*,\s*poster", webpage or "",
            re.S | re.I):
        text = _html.unescape(block[1])
        for match in re.finditer(
                r"https?://[^\s\"'<>]+?\.mp4(?:\?[^\s\"'<>]*)?", text):
            sources.append(match.group(0))
    for match in re.finditer(
            r"<(?:video|source)\b[^>]*\bsrc=[\"']([^\"']+\.mp4(?:\?[^\"']*)?)[\"']",
            webpage or "", re.S | re.I):
        sources.append(_html.unescape(match.group(1)))
    return sources


class HotNtubesIE(InfoExtractor):
    IE_NAME = "hotntubes"
    _VALID_URL = (
        r"https?://(?:www\.)?hotntubes\.com/(?:to|too)/"
        r"(?P<id>\d+)(?:[-_/][^/?#]*)?"
        r"(?:[?#].*)?$"
    )
    _TESTS = [
        {
            "url": (
                "https://hotntubes.com/to/"
                "2918272-so_slutty_so_perfect_so_helpless.html"
            ),
            "info_dict": {
                "id": "2918272",
                "title": "So Slutty So Perfect So Helpless",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(
            url, video_id, headers={"User-Agent": _USER_AGENT})
        webpage_url = _og(webpage, "og:url") or url

        title = _page_title(webpage) or f"Video {video_id}"
        thumbnail = _og(webpage, "og:image")

        formats = []
        seen = set()
        for raw in _player_sources(webpage):
            format_url = urljoin(webpage_url, raw)
            if not format_url.startswith(("http://", "https://")):
                continue
            if format_url in seen:
                continue
            seen.add(format_url)
            ext = determine_ext(format_url) or "mp4"
            if ext != "mp4":
                continue
            format_id = "mp4"
            height = re.search(r"\.(\d{3,4})\.mp4", format_url)
            if height:
                format_id = f"mp4-{height.group(1)}"
                formats.append({
                    "url": format_url,
                    "ext": "mp4",
                    "format_id": format_id,
                    "height": int(height.group(1)),
                    "http_headers": {"Referer": webpage_url},
                })
            else:
                formats.append({
                    "url": format_url,
                    "ext": "mp4",
                    "format_id": format_id,
                    "http_headers": {"Referer": webpage_url},
                })

        if not formats:
            raise ExtractorError(
                "No downloadable MP4 source found", expected=True)

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": webpage_url,
        }
        if thumbnail:
            info["thumbnail"] = urljoin(webpage_url, thumbnail)
        return info

"""yt-dlp extractor plugin for peekvids.com.

PeekVids pages carry a schema.org ``VideoObject`` block, an HLS ``<source>`` in
the player and a numeric video id in the rating button.  The site's
``/v-alt/<id>`` endpoint returns the direct MP4s for that id; the endpoint is
what the page's own player uses when the HLS manifest is unavailable.

This plugin replaces yt-dlp's bundled ``PeekVidsIE``, whose ``<video data-id>``
lookup no longer matches the current page markup.  The bundled extractor also
covers playvids.com; this plugin intentionally handles peekvids.com only.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/peekvids
    ln -s "$PWD/yt_dlp_plugins" \
        ~/.config/yt-dlp/plugins/peekvids/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    url_or_none,
)

__all__ = ["PeekVidsIE"]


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


def _detail_rows(webpage):
    """Return ``{label: [text, ...]}`` for the page's detail rows."""
    block = re.search(
        r'<div\b[^>]*class=["\'][^"\']*detail-video-block[^"\']*["\'][^>]*>'
        r"(.*?)</div>", webpage or "", re.S | re.I)
    rows = {}
    if not block:
        return rows
    for chunk in re.findall(r"<li\b[^>]*>(.*?)</li>", block.group(1), re.S | re.I):
        label = re.search(
            r"(Pornstar|Category|Related Channels|Tags)\s*:", chunk, re.I)
        if not label:
            continue
        rows[label.group(1).casefold()] = [
            _clean_text(text)
            for _href, text in re.findall(
                r"<a\b[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>",
                chunk, re.S | re.I) if _clean_text(text)]
    return rows


class PeekVidsIE(InfoExtractor):
    IE_NAME = "peekvids"
    _VALID_URL = (
        r"https?://(?:www\.)?peekvids\.com/"
        r"(?:(?:v|pc)/[^/?#]+/|embed/?\?(?:[^#]*&)?v=)"
        r"(?P<id>[^/?#&]+)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.peekvids.com/v/"
                "xxxteenworld-free-teen-porn-video/JWj945Lg8uA"
            ),
            "info_dict": {
                "id": "1772722",
                "display_id": "JWj945Lg8uA",
                "title": "xxxteenworld - free teen porn video 28",
                "ext": "mp4",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]

    def _real_extract(self, url):
        display_id = self._match_id(url)
        webpage = self._download_webpage(url, display_id, expected_status=429)
        if ("Rate Limit Exceeded" in webpage
                or "too many requests from you" in webpage):
            raise ExtractorError(
                "PeekVids rate limited the request with a captcha. Wait a "
                "while, or pass the captcha in a browser and provide cookies.",
                expected=True)

        parts = urllib.parse.urlsplit(url)
        if parts.path.rstrip("/").endswith("/embed"):
            canonical = _first_group(
                webpage,
                r'<link\b[^>]*\brel=["\']?canonical["\']?[^>]*'
                r'\bhref=["\']([^"\']+)')
            if canonical and "/v/" in canonical:
                url = canonical
                display_id = self._match_id(url)
                webpage = self._download_webpage(url, display_id)

        video_id = (
            _first_group(webpage, r'\bdata-item=["\'](\d+)["\']')
            or _first_group(webpage, r"get_related_videos/(\d+)")
            or _first_group(webpage, r"<video\b[^>]*\bdata-id=[\"']?(\w+)")
            or display_id)

        formats = []
        seen = set()

        def add_format(source_url, height=None, format_id=None):
            source_url = url_or_none(source_url)
            if not source_url or source_url in seen:
                return
            seen.add(source_url)
            entry = {
                "url": source_url,
                "http_headers": {"Referer": url},
            }
            ext = determine_ext(source_url, None)
            if ext:
                entry["ext"] = ext
            if height:
                entry["height"] = int_or_none(height)
            if format_id:
                entry["format_id"] = format_id
            formats.append(entry)

        try:
            sources = self._download_json(
                f"https://www.peekvids.com/v-alt/{video_id}", video_id,
                note="Downloading list of source files",
                fatal=False)
        except ExtractorError:
            sources = None
        if isinstance(sources, dict):
            for key, value in sources.items():
                if not isinstance(value, str):
                    continue
                height = None
                match = re.fullmatch(r"data-src(\d{3,4})", key)
                if match:
                    height = match.group(1)
                add_format(value, height=height,
                           format_id=f"mp4-{height}" if height else "mp4")

        for source_html in re.findall(
                r"<(?:video|source)\b[^>]*\bsrc=[\"']([^\"']+)[\"']",
                webpage, re.S | re.I):
            source = _html.unescape(source_html)
            if determine_ext(source, None) == "m3u8":
                add_format(source, format_id="hls")
            else:
                add_format(source, format_id="page")

        if not formats:
            raise ExtractorError(
                "No downloadable source found", expected=True)

        info = self._search_json_ld(
            webpage, video_id, expected_type="VideoObject", default={})
        info.pop("url", None)
        info.setdefault("thumbnail", _og(webpage, "og:image"))

        rows = _detail_rows(webpage)
        title = _first_group(
            webpage, r'<h1\b[^>]*class=["\'][^"\']*title-video[^"\']*["\'][^>]*>(.*?)</h1>')
        if not title:
            title = _clean_text(info.get("title"))
            if title:
                title = re.sub(r"\s*,[^,]+$", "", title)
        description = _first_group(
            webpage,
            r'<div\b[^>]*detail-video-block[^>]*>.*?<p\b[^>]*>(.*?)</p>')
        uploader = _first_group(
            webpage,
            r'<h2\b[^>]*class=["\'][^"\']*title-channel[^"\']*["\'][^>]*>'
            r".*?<a\b[^>]*>(.*?)</a>")

        return {
            "id": video_id,
            "display_id": display_id,
            "title": title or self._generic_title(url),
            "description": description or _clean_text(info.get("description")),
            "thumbnail": info.get("thumbnail") or _og(webpage, "og:image"),
            "timestamp": info.get("timestamp"),
            "duration": info.get("duration"),
            "view_count": int_or_none(info.get("view_count")),
            "uploader": uploader,
            "categories": rows.get("category") or None,
            "tags": rows.get("tags") or None,
            "age_limit": 18,
            "formats": formats,
            "webpage_url": url,
        }

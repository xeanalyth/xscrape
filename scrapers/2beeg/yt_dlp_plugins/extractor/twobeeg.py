"""yt-dlp extractor plugin for 2beeg.me.

2beeg serves a server-rendered scene page with a direct MP4 URL in
``og:video:url`` and the video ``<source>`` element, Open Graph artwork and a
``video:duration`` meta tag.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/2beeg
    ln -s "$PWD/yt_dlp_plugins" \
        ~/.config/yt-dlp/plugins/2beeg/yt_dlp_plugins
"""

from __future__ import annotations

import html
import re
from typing import Any, Dict, List, Optional

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext

__all__ = ["TwoBeegIE"]

# The host rejects the full Chrome UA string with HTTP 403 from this client;
# a minimal Mozilla token passes the request without changing the page.
_USER_AGENT = "Mozilla/5.0"
_BASE = "https://2beeg.me"
_GENERIC_DESCRIPTION_RE = re.compile(
    r"(?i)^(?:look\s+hard\s+porn\s+videos\b|top\s+action\s+in\s+the\s+latest\b)")


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", html.unescape(str(value or ""))).strip()


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag or "", re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _meta(markup: str, name: str) -> Optional[str]:
    wanted = name.casefold()
    for tag in re.findall(r"<meta\b[^>]*>", markup or "", re.I):
        key = (_attr(tag, "property") or _attr(tag, "name") or "").casefold()
        if key == wanted:
            value = _attr(tag, "content")
            if value is not None:
                return value
    return None


def _canonical_url(markup: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", markup or "", re.I):
        rel = (_attr(tag, "rel") or "").casefold()
        if "canonical" in rel.split():
            href = _attr(tag, "href")
            if href:
                return href
    return _meta(markup, "og:url") or fallback


def _clean_title(value: Any) -> str:
    text = _clean_text(value)
    return re.sub(r"(?i)\s+hot\s+video\s*$", "", text).strip()


def _parse_duration(value: Any) -> Optional[int]:
    text = _clean_text(value)
    if not text:
        return None
    if re.fullmatch(r"\d+", text):
        return int(text) or None
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total or None
    return None


class TwoBeegIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?2beeg\.(?:me|mobi)/"
        r"video/(?P<id>\d+)/(?P<slug>[^/?#]+)\.html(?:[?#].*)?$"
    )
    _TESTS = [
        {
            "url": (
                "https://2beeg.me/video/260864/"
                "my-dirty-hobby-dirtytina-extremste-schwanzsucht.html"
            ),
            "info_dict": {
                "id": "260864",
                "title": "My Dirty Hobby DirtyTina Extremste Schwanzsucht",
                "ext": "mp4",
                "duration": 367,
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group("id")
        webpage = self._download_webpage(
            url,
            video_id,
            headers={"User-Agent": _USER_AGENT, "Referer": f"{_BASE}/"},
        )

        title = ""
        h1 = re.search(r"<h1\b[^>]*>(.*?)</h1>", webpage, re.S | re.I)
        if h1:
            title = _clean_text(re.sub(r"<[^>]+>", " ", h1.group(1)))
        if not title:
            title = _clean_title(self._og_search_title(webpage, default=None))
        if not title:
            title = _clean_title(self._html_extract_title(webpage, default=None))
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        format_url = (
            _meta(webpage, "og:video:url")
            or _meta(webpage, "og:video")
        )
        if not format_url:
            link = re.search(
                r'<link\b[^>]*\brel="video_src"[^>]*>', webpage, re.I)
            if link:
                format_url = _attr(link.group(0), "href")
        if not format_url:
            source = re.search(
                r'<source\b[^>]*\bsrc\s*=\s*(["\'])(.*?)\1',
                webpage, re.I | re.S)
            if source:
                format_url = html.unescape(source.group(2)).strip()
        if not format_url:
            raise ExtractorError(
                "No downloadable video file found on the page",
                expected=True)

        formats: List[Dict[str, Any]] = [{
            "url": format_url,
            "ext": determine_ext(format_url) or "mp4",
            "format_id": "mp4",
            "http_headers": {
                "User-Agent": _USER_AGENT,
                "Referer": url,
            },
        }]

        duration = _parse_duration(_meta(webpage, "video:duration"))
        if not duration:
            clock = re.search(
                r'fa-clock-o"[^>]*>\s*</i>\s*([^<]+)', webpage, re.I)
            if clock:
                duration = _parse_duration(clock.group(1))

        thumbnail = _meta(webpage, "og:image")
        if not thumbnail:
            thumbnail = _meta(webpage, "image_src")

        description = _clean_text(_meta(webpage, "description"))
        if not description or _GENERIC_DESCRIPTION_RE.match(description):
            description = None

        tags = []
        info_block = re.search(
            r'<div class="info">.*?</div>\s*(?:<span>|<h2>)',
            webpage, re.S | re.I)
        if info_block:
            for tag_match in re.finditer(
                    r'<a\b[^>]*href="[^"]*/tube/[^"]*"[^>]*>(.*?)</a>',
                    info_block.group(0), re.S | re.I):
                name = _clean_text(re.sub(r"<[^>]+>", " ", tag_match.group(1)))
                if name and name not in tags:
                    tags.append(name)

        info = {
            "id": video_id,
            "display_id": mobj.group("slug"),
            "title": title,
            "formats": formats,
            "webpage_url": _canonical_url(webpage, url),
            "age_limit": 18,
        }
        if duration:
            info["duration"] = duration
        if thumbnail:
            info["thumbnail"] = thumbnail
        if description:
            info["description"] = description
        if tags:
            info["tags"] = tags
        return info

"""yt-dlp extractor plugin for porntry.com.

PornTry is a KVS-style tube.  Video pages expose OpenGraph metadata plus
``<source>`` tags and download links pointing at the same ``get_file`` MP4
endpoints in 480p/720p (and sometimes higher) qualities.  Some listed qualities
return HTTP 404 from the CDN, so unreachable candidates are probed and dropped
before yt-dlp selects a format.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/porntry
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/porntry/yt_dlp_plugins
"""

from __future__ import annotations

import html
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    urljoin,
)

__all__ = ["PorntryIE"]

_ATTR_RE = re.compile(
    r"(?P<key>[^\s=/>]+)\s*=\s*(?P<quote>[\"'])(?P<value>.*?)(?P=quote)",
    re.S,
)
_SOURCE_RE = re.compile(r"<source\b(?P<attrs>[^>]*)>", re.I)
_DOWNLOAD_RE = re.compile(
    r'<a\b[^>]*class=["\'][^"\']*video-links__link[^"\']*["\'][^>]*'
    r'href=["\'](?P<url>[^"\']+)["\'][^>]*>(?P<label>[^<]*)</a>',
    re.I,
)
_TITLE_SUFFIX_RE = re.compile(r"\s*[-\u2013|]\s*PornTry(?:\.com)?\s*$", re.I)


def _attrs(tag):
    return {
        match.group("key").lower(): html.unescape(match.group("value"))
        for match in _ATTR_RE.finditer(tag)
    }


def _clean_text(value):
    return " ".join(
        html.unescape(re.sub(r"<[^>]+>", " ", str(value or ""))).split())


def _absolute_url(value, base):
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urljoin(base, text)


def _height(value):
    match = re.search(r"(?<!\d)(\d{3,4})\s*p\b", str(value or ""), re.I)
    return int(match.group(1)) if match else None


class PorntryIE(InfoExtractor):
    IE_NAME = "porntry"
    _VALID_URL = r"""(?x)
        https?://(?:www\.)?porntry\.com/
        (?:videos|embed)/
        (?P<id>\d+)
        (?:/(?P<hash>[0-9a-f]+))?
        /?(?:[?#].*)?$
    """
    _TESTS = [
        {
            "url": (
                "https://www.porntry.com/videos/22561128/"
                "c39d75043ea15f3083897cb06bcc474f/"
            ),
            "info_dict": {
                "id": "22561128",
                "ext": "mp4",
                "title": "Lucianna & Tahnee - Rebel Girls pt1",
                "cast": ["Lucianna", "Tahnee"],
                "tags": ["Girls Out West"],
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://www.porntry.com/embed/22561128",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(
            url, video_id, note="Downloading video page")

        page_url = self._search_regex(
            r'<link\b[^>]*\brel=["\']?canonical["\']?[^>]*'
            r'\bhref=["\']([^"\']+)["\']',
            webpage, "canonical URL", default=url, flags=re.I)
        page_url = _absolute_url(page_url, url) or url

        title = _clean_text(
            self._html_search_regex(
                r'<h1\b[^>]*class=["\'][^"\']*headline__title[^"\']*["\'][^>]*>'
                r"(?P<title>.*?)</h1>",
                webpage, "title", default=None)
            or self._og_search_title(webpage, default=None)
            or self._html_extract_title(webpage, default=None))
        title = _TITLE_SUFFIX_RE.sub("", title).strip()
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        formats = []
        seen = set()

        def add_format(source_url, label=None):
            source_url = _absolute_url(source_url, page_url)
            if not source_url or source_url in seen:
                return
            seen.add(source_url)
            ext = determine_ext(source_url)
            if ext not in ("mp4", "m4v", "webm", "mov"):
                return
            height = _height(label) or _height(source_url)
            fmt = {
                "url": source_url,
                "ext": ext,
                "http_headers": {
                    "Referer": page_url,
                },
            }
            if height:
                fmt["height"] = height
                fmt["format_id"] = f"{height}p"
            else:
                fmt["format_id"] = ext
            formats.append(fmt)

        # The download links carry reliable "480p"/"720p" labels.  The
        # <source> tags can repeat the same URL under different labels, so
        # treat the download links as authoritative and only use <source>
        # entries for URLs the download list does not mention.
        for match in _DOWNLOAD_RE.finditer(webpage):
            href = html.unescape(match.group("url"))
            if "/get_file/" not in href and not re.search(
                    r"\.(?:mp4|m4v|webm|mov)(?:[?#]|$)", href, re.I):
                continue
            add_format(href, match.group("label"))

        for match in _SOURCE_RE.finditer(webpage):
            attrs = _attrs(match.group("attrs"))
            source_url = attrs.get("src")
            if not source_url:
                continue
            add_format(
                source_url,
                attrs.get("label") or attrs.get("title") or attrs.get("res"))

        if not formats:
            raise ExtractorError(
                "No downloadable video file found on the page", expected=True)

        # Listed renditions can point at a CDN object that returns 404 (for
        # example a 720p entry whose file is missing while 480p works).  Probe
        # each candidate so yt-dlp never selects a dead "best" format.
        self._check_formats(formats, video_id)
        if not formats:
            raise ExtractorError(
                "No reachable video file found on the page", expected=True)

        thumbnail = _absolute_url(
            self._og_search_thumbnail(webpage, default=None), page_url)
        if not thumbnail:
            thumbnail = _absolute_url(
                self._search_regex(
                    r"<video\b[^>]*\bposter=[\"']([^\"']+)[\"']",
                    webpage, "poster", default=None),
                page_url)

        cast = []
        for name in re.findall(
                r'<a\b[^>]*class=["\'][^"\']*video-links__link[^"\']*["\'][^>]*'
                r'href=["\'][^"\']*/models/[^"\']+["\'][^>]*>(.*?)</a>',
                webpage, re.S | re.I):
            name = _clean_text(name)
            if name:
                cast.append(name)
        cast = list(dict.fromkeys(cast))

        tags = []
        for name in re.findall(
                r'<a\b[^>]*class=["\'][^"\']*video-links__link[^"\']*["\'][^>]*'
                r'href=["\'][^"\']*/categories/[^"\']+["\'][^>]*>(.*?)</a>',
                webpage, re.S | re.I):
            name = _clean_text(name)
            if name:
                tags.append(name)
        tags = list(dict.fromkeys(tags))

        uploader = None
        added = re.search(
            r"Added by:\s*</span>.*?<span>\s*(.*?)\s*</span>",
            webpage, re.S | re.I)
        if added:
            uploader = _clean_text(added.group(1))

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": page_url,
        }
        if thumbnail:
            info["thumbnail"] = thumbnail
        if cast:
            info["cast"] = cast
        if tags:
            info["tags"] = tags
        if uploader:
            info["uploader"] = uploader
        return info

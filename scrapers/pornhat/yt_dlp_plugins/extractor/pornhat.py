"""yt-dlp extractor plugin for pornhat.com.

PornHat serves each video from a KVS-style page with plain HTML5 ``<source>``
tags.  The stock generic/html5 extractor can find them, but it keeps duplicate
sources (for example the ``Auto`` and ``360p`` entries that point at the same
URL) and builds messy titles.

The ``get_file/.../name_720p.mp4/`` URLs look like direct MP4s but usually
redirect to an HLS master playlist on ``cdn.privatehost.com``.  The plugin
therefore parses one source as HLS first and only falls back to the <source>
tags as direct files when that fails.

The page also carries a schema.org ``VideoObject`` block with the clean title,
duration, upload date, studio, cast and tags, which this plugin uses.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/pornhat
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/pornhat/yt_dlp_plugins
"""

from __future__ import annotations

import datetime
import html
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    parse_duration,
    parse_iso8601,
    str_or_none,
    urljoin,
)

__all__ = ["PornHatIE"]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

_SOURCE_RE = re.compile(r"<source\b(?P<attrs>[^>]*)>", re.I)
_ATTR_RE = re.compile(
    r"(?P<key>[^\s=/>]+)\s*=\s*(?P<quote>[\"'])(?P<value>.*?)(?P=quote)",
    re.S,
)
_LD_JSON_RE = re.compile(
    r"<script\b[^>]+type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
    re.I | re.S,
)


def _attrs(tag):
    return {
        match.group("key").lower(): html.unescape(match.group("value"))
        for match in _ATTR_RE.finditer(tag)
    }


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
    return re.sub(r"\s*[-\u2013|]\s*PORNHAT(?:\.COM)?\s*$", "", title, flags=re.I)


def _height(value):
    text = str(value or "")
    match = re.search(r"(?<!\d)(\d{3,4})\s*p\b", text, re.I)
    if match:
        return int(match.group(1))
    match = re.fullmatch(r"\s*(\d{3,4})\s*", text)
    return int(match.group(1)) if match else None


def _upload_date(value):
    timestamp = parse_iso8601(str(value or ""))
    if timestamp is not None:
        return datetime.datetime.fromtimestamp(
            timestamp, datetime.timezone.utc
        ).strftime("%Y%m%d")
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(value or ""))
    return "".join(match.groups()) if match else None


def _names(value):
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    names = []
    for item in value:
        name = str(item or "").strip()
        if name and name.casefold() not in {n.casefold() for n in names}:
            names.append(name)
    return names


def _source_entries(webpage, page_url):
    """Return unique source URLs with their labels and inferred heights."""
    order = []
    entries = {}
    for match in _SOURCE_RE.finditer(webpage):
        attrs = _attrs(match.group("attrs"))
        src = attrs.get("src")
        if not src:
            continue
        if attrs.get("type") and not attrs["type"].lower().startswith("video/"):
            continue
        format_url = urljoin(page_url, src)
        if not format_url.startswith(("http://", "https://")):
            continue

        label = (
            attrs.get("label")
            or attrs.get("title")
            or attrs.get("res")
            or attrs.get("data-res")
            or ""
        )
        if format_url not in entries:
            entries[format_url] = {"url": format_url, "height": None}
            order.append(format_url)
        height = _height(label) or _height(format_url)
        if height:
            entries[format_url]["height"] = max(
                entries[format_url]["height"] or 0, height
            )
    return [entries[url] for url in order]


def _source_formats(webpage, page_url):
    """Return one direct format per unique source URL."""
    formats = []
    used_ids = set()
    for entry in _source_entries(webpage, page_url):
        format_url = entry["url"]
        height = entry["height"]
        fmt = {
            "url": format_url,
            "ext": determine_ext(format_url) or "mp4",
            "http_headers": {
                "User-Agent": _USER_AGENT,
                "Referer": page_url,
            },
        }
        if height:
            fmt["height"] = height
        format_id = f"{height}p" if height else (determine_ext(format_url) or "source")
        if format_id in used_ids:
            base = format_id
            index = 2
            while f"{base}-{index}" in used_ids:
                index += 1
            format_id = f"{base}-{index}"
        used_ids.add(format_id)
        fmt["format_id"] = format_id
        formats.append(fmt)

    formats.sort(key=lambda item: item.get("height") or 0)
    return formats


class PornHatIE(InfoExtractor):
    _VALID_URL = r"""(?x)
        https?://(?:www\.)?pornhat\.com/
        (?:
            video/(?:
                (?P<id>\d+)(?:/(?P<display_id>[^/?#]+))?
                |
                (?P<slug>[^/?#]+)
            )/?
            |
            embed/(?P<embed_id>\d+)/?
        )
    """

    _TESTS = [
        {
            "url": (
                "https://www.pornhat.com/video/"
                "emily-norman-oils-her-big-ass-until-it-shines-"
                "for-the-whole-bangbros-crew/"
            ),
            "info_dict": {
                "id": "817231",
                "ext": "mp4",
                "title": (
                    "Emily Norman oils her big ass until it shines "
                    "for the whole BangBros crew"
                ),
                "upload_date": "20261202",
                "duration": 899,
                "age_limit": 18,
                "uploader": "Bang Bros",
                "thumbnail": (
                    "https://static.pornhat.com/contents/videos_screenshots/"
                    "817000/817231/640x360/1.jpg"
                ),
            },
            "params": {"skip_download": True},
        },
        {
            "url": (
                "https://pornhat.com/video/817231/"
                "emily-norman-oils-her-big-ass-until-it-shines-"
                "for-the-whole-bangbros-crew/"
            ),
            "only_matching": True,
        },
        {
            "url": "https://www.pornhat.com/embed/817231",
            "only_matching": True,
        },
    ]

    def _json_ld(self, webpage, video_id):
        for match in _LD_JSON_RE.finditer(webpage):
            data = self._parse_json(match.group(1), video_id, fatal=False)
            if isinstance(data, dict) and data.get("@type") in (
                "VideoObject",
                "Movie",
            ):
                return data
        return {}

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group("id")
        display_id = mobj.group("display_id") or mobj.group("slug")
        embed_id = mobj.group("embed_id")

        if embed_id:
            # The embed page only redirects to the canonical watch page.
            video_id = embed_id
            embed_page = self._download_webpage(
                url,
                video_id,
                note="Downloading embed page",
                headers={"User-Agent": _USER_AGENT},
            )
            page_url = _canonical_url(embed_page) or url
            webpage = self._download_webpage(
                page_url,
                video_id,
                note="Downloading video page",
                headers={"User-Agent": _USER_AGENT},
            )
        else:
            webpage = self._download_webpage(
                url,
                video_id or display_id or "video",
                note="Downloading video page",
                headers={"User-Agent": _USER_AGENT},
            )
            page_url = (
                _canonical_url(webpage)
                or self._og_search_url(webpage, default=None)
                or url
            )
            video_id = (
                video_id
                or self._search_regex(
                    r"/video/(\d+)/", page_url, "video id", default=None
                )
                or self._search_regex(
                    r'data-video_id=["\'](\d+)["\']',
                    webpage,
                    "video id",
                    default=None,
                )
                or display_id
            )

        if not display_id:
            display_id = self._search_regex(
                r"/video/\d+/([^/?#]+)/?", page_url, "display id", default=None
            )

        ld = self._json_ld(webpage, video_id)
        title = _clean_title(
            str_or_none(ld.get("name"))
            or self._og_search_title(webpage, default=None)
            or self._html_extract_title(webpage, default=None)
        )
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        # PornHat's ``get_file/.../name_720p.mp4/`` URLs look like direct
        # MP4s but usually redirect to an HLS master playlist.  Ask yt-dlp to
        # parse one source URL as HLS first; only treat the <source> tags as
        # direct files when that fails.
        formats = []
        entries = _source_entries(webpage, page_url)
        if entries:
            candidate = max(
                entries, key=lambda entry: entry.get("height") or 0)["url"]
            try:
                formats = self._extract_m3u8_formats(
                    candidate,
                    video_id,
                    "mp4",
                    entry_protocol="m3u8_native",
                    m3u8_id="hls",
                    fatal=False,
                    headers={
                        "User-Agent": _USER_AGENT,
                        "Referer": page_url,
                    },
                )
            except ExtractorError:
                formats = []
            for fmt in formats:
                fmt.setdefault("http_headers", {}).setdefault(
                    "Referer", page_url)
        if not formats:
            formats = _source_formats(webpage, page_url)
        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True
            )

        author = ld.get("author")
        if isinstance(author, dict):
            author = author.get("name")
        uploader = str_or_none(author)

        tags = _names(ld.get("keywords"))
        info = {
            "id": str(video_id),
            "display_id": display_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": page_url,
            "thumbnail": (
                str_or_none(ld.get("thumbnailUrl"))
                or self._og_search_thumbnail(webpage, default=None)
            ),
            "description": (
                str_or_none(ld.get("description"))
                or self._og_search_description(webpage, default=None)
            ),
            "duration": parse_duration(str_or_none(ld.get("duration"))),
            "upload_date": _upload_date(ld.get("uploadDate")),
            "cast": _names(ld.get("actor")),
            "tags": tags,
            "view_count": int_or_none(
                (ld.get("interactionStatistic") or {}).get(
                    "userInteractionCount"
                )
                if isinstance(ld.get("interactionStatistic"), dict)
                else None
            ),
        }
        if uploader:
            info["uploader"] = uploader
        return info

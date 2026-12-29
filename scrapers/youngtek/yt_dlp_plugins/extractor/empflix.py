"""yt-dlp extractor plugin for empflix.com.

EMPFlix scene pages (part of the Youngtek tube aggregator) expose the signed MP4
qualities directly in an HTML5 ``<video id="video-player">`` element with one
``<source>`` per resolution, alongside a schema.org ``VideoObject`` block.
Older pages only return the player markup from
``/ajax/video-player/<id>``, which this plugin uses as a fallback.

This plugin replaces yt-dlp's bundled ``EMPFlixIE`` (yt-dlp 2026.12.12 at the
time of writing), whose URL pattern rejects locale-prefixed URLs such as
``/fr/<category>/<slug>/video<id>`` and whose AJAX-only flow misses the inline
player sources.
"""

from __future__ import annotations

import html as _html
import json
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    int_or_none,
    url_or_none,
)

__all__ = ["EMPFlixIE"]

BASE = "https://www.empflix.com"

_VIDEO_BLOCK_RE = re.compile(
    r"<video\b[^>]*\bid=[\"']video-player[\"'][^>]*>(.*?)</video>",
    re.S | re.I)
_SOURCE_RE = re.compile(
    r"<source\b[^>]*\bsrc=[\"'](?P<src>[^\"']+)[\"'][^>]*>", re.I)
_SIZE_RE = re.compile(r"\bsize=[\"'](?P<size>\d+)[\"']", re.I)
_TYPE_RE = re.compile(r"\btype=[\"']video/(?P<ext>[\w]+)[\"']", re.I)
_TITLE_SUFFIX_RE = re.compile(
    r"\s+(?:-\s+)?EMPFlix(?:\.[A-Za-z]+)?"
    r"(?:\s+(?:Porn Videos|Vid[eé]os Porno))?\s*$",
    re.I)


def _clean_text(value):
    if value is None:
        return None
    text = re.sub(r"<[^>]+>", " ", str(value))
    return re.sub(r"\s+", " ", _html.unescape(text)).strip() or None


def _attr(tag, name):
    match = re.search(
        r"(?<![\w-])%s\s*=\s*([\"'])(.*?)\1" % re.escape(name),
        tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _meta_content(webpage, *keys):
    wanted = {key.casefold() for key in keys}
    for tag in re.findall(r"<meta\b[^>]*>", webpage or "", re.I):
        key = (_attr(tag, "property") or _attr(tag, "name")
               or _attr(tag, "itemprop") or "")
        if key.casefold() not in wanted:
            continue
        content = _attr(tag, "content")
        if content:
            return content
    return None


def _canonical(webpage, fallback):
    for tag in re.findall(r"<link\b[^>]*>", webpage or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urllib.parse.urljoin(fallback, href)
    return fallback


def _clean_title(value):
    """Strip the site suffix from a ``<title>``/OpenGraph title."""
    title = _clean_text(value)
    if not title:
        return None
    return _TITLE_SUFFIX_RE.sub("", title).strip() or None


def _video_object(webpage):
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>", webpage or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip(), strict=False)
        except (TypeError, ValueError):
            continue
        items = data if isinstance(data, list) else [data]
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            items = list(items) + list(data["@graph"])
        for item in items:
            if not isinstance(item, dict):
                continue
            kind = item.get("@type")
            kinds = kind if isinstance(kind, list) else [kind]
            if any(str(value or "").casefold() == "videoobject"
                   for value in kinds):
                return item
    return {}


def _duration(value):
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value) or None
    text = str(value).strip()
    if text.isdigit():
        return int(text) or None
    match = re.fullmatch(
        r"P?(?:(?P<days>\d+)D)?T?(?:(?P<hours>\d+)H)?"
        r"(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+(?:\.\d+)?)S)?",
        text, re.I)
    if not match or not any(match.groupdict().values()):
        return None
    parts = match.groupdict()
    return int(
        float(parts["days"] or 0) * 86400
        + float(parts["hours"] or 0) * 3600
        + float(parts["minutes"] or 0) * 60
        + float(parts["seconds"] or 0)) or None


def _upload_date(value):
    match = re.search(
        r"(?P<year>\d{4})[-/](?P<month>\d{1,2})[-/](?P<day>\d{1,2})",
        str(value or ""))
    if not match:
        return None
    return (
        f"{match.group('year')}{int(match.group('month')):02d}"
        f"{int(match.group('day')):02d}")


def _source_formats(markup, referer):
    formats = []
    for match in _SOURCE_RE.finditer(markup or ""):
        src = _html.unescape(match.group("src"))
        if not src:
            continue
        size_match = _SIZE_RE.search(match.group(0))
        type_match = _TYPE_RE.search(match.group(0))
        height = int_or_none(
            size_match.group("size") if size_match else None)
        formats.append({
            "url": src,
            "format_id": f"{height}p" if height else None,
            "height": height,
            "ext": type_match.group("ext") if type_match else "mp4",
            "http_headers": {"Referer": referer},
        })
    return formats


def _page_source_formats(webpage, referer=BASE + "/"):
    """Return formats from the in-page ``<video id="video-player">`` block."""
    block = _VIDEO_BLOCK_RE.search(webpage or "")
    if not block:
        return []
    return _source_formats(block.group(1), referer)


def _player_fallback_formats(player_html, referer=BASE + "/"):
    """Return formats from the ``/ajax/video-player/<id>`` HTML fragment."""
    formats = _page_source_formats(player_html, referer)
    if formats:
        return formats
    return _source_formats(player_html, referer)


def _scene_tags(webpage):
    """Return deduplicated tags from the badge block and ``#video-data``."""
    names = []
    seen = set()

    def add(value):
        name = _clean_text(value)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            names.append(name)

    start = (webpage or "").find("video-detail-badges")
    if start >= 0:
        end = webpage.find("video-detail-description", start)
        if end < 0:
            close = re.search(r"</div>", webpage[start:], re.I)
            end = start + close.end() if close else start + 8000
        badges = webpage[start:end]
        for attrs, body in re.findall(
                r"<a\b([^>]*)>(.*?)</a>", badges, re.S | re.I):
            classes = (_attr(attrs, "class") or "").split()
            if "badge-video" not in classes or "badge-video-info" in classes:
                continue
            href = _attr(attrs, "href") or ""
            if "/profile/" in href:
                continue
            add(body)

    data_match = re.search(
        r"<div\b[^>]*\bid=[\"']video-data[\"'][^>]*>(.*?)</div>",
        webpage or "", re.S | re.I)
    if data_match:
        try:
            data = json.loads(_html.unescape(data_match.group(1)).strip())
        except (TypeError, ValueError):
            data = {}
        raw = data.get("tags") if isinstance(data, dict) else None
        if isinstance(raw, list):
            for value in raw:
                add(value)
        elif isinstance(raw, str):
            for value in raw.split(","):
                add(value)
    return names


def _uploader(webpage):
    start = (webpage or "").find("video-detail-badges")
    if start < 0:
        return None
    end = webpage.find("video-detail-description", start)
    badges = webpage[start:end if end >= 0 else start + 8000]
    for attrs, body in re.findall(
            r"<a\b([^>]*)>(.*?)</a>", badges, re.S | re.I):
        href = _attr(attrs, "href") or ""
        if "/profile/" in href:
            return _clean_text(body)
    return None


class EMPFlixIE(InfoExtractor):
    IE_NAME = "empflix"
    _VALID_URL = (
        r"https?://(?:(?:www|player)\.)?empflix\.com/"
        r"(?:"
        r"(?:[a-z]{2}/)?[^/?#]+/(?P<display_id>[^/?#]+)/video(?P<id>\d+)"
        r"|(?:[a-z]{2}/)?video/(?P<short_id>\d+)"
        r"|videos/(?P<legacy_slug>[^/?#]+?)-(?P<legacy_id>\d+)\.html"
        r")(?:[/?#]|$)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.empflix.com/fr/bigcock-porn/"
                "sexy-petite-blonde-teen-piper-perri/video1840439"
                "?utm_medium=organic&utm_source=yasmartcamera"
            ),
            "only_matching": True,
        },
        {
            "url": (
                "https://www.empflix.com/amateur-porn/"
                "Amateur-Finger-Fuck/video33051"
            ),
            "only_matching": True,
        },
        {
            "url": "https://player.empflix.com/video/1840439",
            "only_matching": True,
        },
        {
            "url": (
                "https://www.empflix.com/videos/"
                "Amateur-Finger-Fuck-33051.html"
            ),
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        match = self._match_valid_url(url)
        video_id = (
            match.group("id")
            or match.group("short_id")
            or match.group("legacy_id")
        )
        display_id = (
            match.group("display_id")
            or match.groupdict().get("legacy_slug")
            or video_id
        )
        webpage = self._download_webpage(url, display_id)

        video = _video_object(webpage)
        title = (
            _clean_title(video.get("name"))
            or _clean_title(_meta_content(webpage, "og:title", "twitter:title"))
            or _clean_title(self._html_extract_title(webpage, default=None))
        )
        if not title:
            raise ExtractorError("Unable to extract EMPFlix video title")

        formats = _page_source_formats(webpage, url)
        if not formats:
            try:
                player_data = self._download_json(
                    f"{BASE}/ajax/video-player/{video_id}", display_id,
                    headers={"Referer": url}, fatal=False)
            except ExtractorError:
                player_data = {}
            player_html = (
                player_data.get("html", "")
                if isinstance(player_data, dict) else "")
            formats = _player_fallback_formats(player_html, url)
        if not formats:
            raise ExtractorError(
                "Unable to extract EMPFlix player configuration", expected=True)

        thumbnails = []
        seen_thumbs = set()
        for value in (
            _meta_content(webpage, "og:image", "twitter:image"),
            video.get("thumbnailUrl"),
            _attr(
                re.search(r"<video\b[^>]*>", webpage or "", re.I).group(0)
                if re.search(r"<video\b[^>]*>", webpage or "", re.I) else "",
                "poster"),
        ):
            thumb = url_or_none(value)
            if thumb and thumb not in seen_thumbs:
                seen_thumbs.add(thumb)
                thumbnails.append({"url": thumb})

        description = _clean_text(video.get("description"))
        if not description:
            paragraph = re.search(
                r"<p\b[^>]*class=[\"'][^\"']*video-detail-description"
                r"[^\"']*[\"'][^>]*>(.*?)</p>", webpage or "", re.S | re.I)
            if paragraph:
                description = _clean_text(paragraph.group(1))
                if description:
                    description = re.sub(
                        r"^\s*Description\s*:\s*", "", description,
                        flags=re.I).strip() or None

        duration = _duration(video.get("duration"))
        if duration is None:
            video_tag = re.search(r"<video\b[^>]*>", webpage or "", re.I)
            if video_tag:
                duration = _duration(_attr(video_tag.group(0), "data-duration"))

        info = {
            "id": video_id,
            "display_id": display_id,
            "title": title,
            "formats": formats,
            "age_limit": self._rta_search(webpage) or 18,
            "webpage_url": _canonical(webpage, url),
        }
        if description:
            info["description"] = description
        if thumbnails:
            info["thumbnails"] = thumbnails
        if duration:
            info["duration"] = duration
        upload_date = _upload_date(video.get("uploadDate"))
        if upload_date:
            info["upload_date"] = upload_date
        tags = _scene_tags(webpage)
        if tags:
            info["tags"] = tags
        uploader = _uploader(webpage)
        if uploader:
            info["uploader"] = uploader
        return info

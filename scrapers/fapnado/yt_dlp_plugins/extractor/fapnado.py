"""yt-dlp extractor plugin for fapnado.xxx.

Fapnado serves a schema.org ``VideoObject`` JSON-LD block and injects direct
MP4 sources into a Fluid Player ``<video>`` tag.  The stock generic extractor
finds both MP4s but keeps the ``(1)``/``(2)`` title suffixes and loses the
cast/categories, so this plugin extracts the structured metadata and labels
the formats.
"""

from __future__ import annotations

import datetime
import html
import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    parse_duration,
    parse_iso8601,
    urljoin,
)

__all__ = ["FapnadoIE"]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

_MP4_RE = re.compile(
    r"""unfurl\(\s*["'](?P<url>[^"']+\.mp4[^"']*)["']\s*\)""",
    re.I,
)
_TITLE_ATTR_RE = re.compile(
    r"""setAttribute\(\s*["']title["']\s*,\s*["'](?P<title>[^"']+)["']\s*\)""",
    re.I,
)
_SOURCE_TAG_RE = re.compile(r"<source\b[^>]*>", re.I)
_UNFURL_KEY = "59230349905716806800799377149365"
_UNFURL_SEGMENT_RE = re.compile(r"/\d+/([^/]+)/")


def _unfash(value):
    """Mirror the page's ``unfash`` hash-descrambling helper."""
    chars = list(value)
    for index in range(len(chars) - 1, -1, -1):
        target = index
        for key_index in range(index, len(_UNFURL_KEY)):
            target += int(_UNFURL_KEY[key_index])
        while target >= len(chars):
            target -= len(chars)
        chars[index], chars[target] = chars[target], chars[index]
    return "".join(chars)


def _unfurl(url):
    """Apply the page's ``unfurl`` helper to a signed media URL."""
    match = _UNFURL_SEGMENT_RE.search(url)
    if not match:
        return url
    scrambled = match.group(1)
    return url.replace(scrambled, _unfash(scrambled), 1)


def _clean_text(value):
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return " ".join(html.unescape(text).split())


def _dedupe(values):
    seen = set()
    result = []
    for value in values:
        text = _clean_text(value)
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def _tag_attr(tag, name):
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag or "", re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _json_ld(webpage, wanted):
    for match in re.finditer(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>'
        r"(.*?)</script>",
        webpage,
        re.S | re.I,
    ):
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item, dict) and item.get("@type") == wanted:
                return item
    return {}


def _og(webpage, prop):
    match = re.search(
        rf'<meta[^>]+(?:property|name)=["\']{re.escape(prop)}["\'][^>]+'
        rf'content=["\']([^"\']*)',
        webpage,
        re.I,
    )
    return html.unescape(match.group(1)).strip() if match else None


def _label_anchors(webpage, label, href_part):
    block = re.search(
        rf'<div[^>]*class="[^"]*\bitem\b[^"]*"[^>]*>\s*'
        rf'{re.escape(label)}\s*:(.*?)</div>',
        webpage,
        re.S | re.I,
    )
    if not block:
        return []
    results = []
    seen = set()
    for match in re.finditer(r"<a\b[^>]*>(.*?)</a>", block.group(1), re.S | re.I):
        href = re.search(
            r'\bhref\s*=\s*(["\'])(.*?)\1', match.group(0), re.S | re.I)
        if not href or href_part not in href.group(2):
            continue
        name = _clean_text(match.group(1))
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        results.append(name)
    return results


def _data_layer_list(webpage, key):
    """Read a comma-separated list from the page's dataLayer object."""
    match = re.search(
        rf"\b{re.escape(key)}\s*=\s*([\"'])(.*?)\1", webpage, re.S | re.I)
    if not match:
        return []
    return _dedupe(part for part in match.group(2).split(","))


def _height(value):
    match = re.search(r"(?<!\d)(\d{3,4})\s*p\b", str(value or ""), re.I)
    if match:
        return int(match.group(1))
    match = re.search(r"(?<!\d)(\d{3,4})(?!\d)", str(value or ""))
    return int(match.group(1)) if match else None


def _upload_date(value):
    timestamp = parse_iso8601(str(value or ""))
    if timestamp is None:
        return None
    return datetime.datetime.fromtimestamp(
        timestamp, datetime.timezone.utc).strftime("%Y%m%d")


class FapnadoIE(InfoExtractor):
    _VALID_URL = r"""(?x)
        https?://(?:www\.)?
        (?:fapnado\.xxx|fapnado\.com)/
        (?:videos|embed)/
        (?P<id>\d+)
    """

    _TESTS = [
        {
            "url": (
                "https://www.fapnado.xxx/videos/116610/"
                "after-party-foursome-lustful-white-chicks-huge-black-"
                "dicks-escalates-quickly/"
            ),
            "info_dict": {
                "id": "116610",
                "ext": "mp4",
                "title": (
                    "After party foursome lustful white chicks & huge black "
                    "dicks escalates quickly"
                ),
                "upload_date": "20221011",
                "duration": 750,
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        # The .xxx mirror currently serves an empty "no-player" page while
        # .com contains the actual Fluid Player sources.  Prefer .com, but keep
        # the original URL (including its slug) so the request is the same one
        # the browser used.
        page_url = re.sub(
            r"(?i)^(https?://(?:www\.)?fapnado)\.xxx/", r"\1.com/", url)
        base, _, query = page_url.partition("?")
        if not base.endswith("/"):
            base += "/"
        page_url = base + ("?" + query if query else "")
        webpage = self._download_webpage(
            page_url,
            video_id,
            note="Downloading video page",
            headers={"User-Agent": _USER_AGENT},
        )

        video = _json_ld(webpage, "VideoObject")
        title = _clean_text(
            video.get("name")
            or _og(webpage, "og:title")
            or self._html_extract_title(webpage, default=None)
        )
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        webpage_url = (
            self._og_search_url(webpage, default=None)
            or urljoin(page_url, url)
        )

        headers = {
            "User-Agent": _USER_AGENT,
            "Referer": webpage_url,
        }
        formats = []
        seen = set()
        entries = []
        # Current pages render the player sources directly in the markup.
        for match in _SOURCE_TAG_RE.finditer(webpage):
            tag = match.group(0)
            source_url = _tag_attr(tag, "src")
            if source_url:
                entries.append((
                    source_url,
                    _tag_attr(tag, "title") or "",
                    _tag_attr(tag, "height"),
                    False,
                ))
        # Older pages build the same tags from unfurl("...") in JavaScript.
        for match in _MP4_RE.finditer(webpage):
            tail = webpage[match.end():match.end() + 400]
            label_match = _TITLE_ATTR_RE.search(tail)
            entries.append((
                match.group("url"),
                label_match.group("title") if label_match else "",
                None,
                True,
            ))

        for raw_url, label, height_attr, needs_unfurl in entries:
            source_url = urljoin(webpage_url, html.unescape(raw_url))
            if needs_unfurl:
                source_url = _unfurl(source_url)
            if source_url in seen:
                continue
            seen.add(source_url)
            height = int_or_none(height_attr) or _height(label)
            if not height:
                height_match = re.search(r"_(\d{3,4})p\.", source_url)
                if height_match:
                    height = int(height_match.group(1))
            packet = {
                "url": source_url,
                "ext": determine_ext(source_url, "mp4"),
                "http_headers": headers,
            }
            if height:
                packet["height"] = height
                packet["format_id"] = f"{height}p"
            else:
                packet["format_id"] = (label or "mp4").casefold().replace(
                    " ", "_")
                if label.casefold() == "hd":
                    packet["preference"] = 1
            formats.append(packet)

        if not formats and video.get("contentUrl"):
            formats.append({
                "url": urljoin(webpage_url, video["contentUrl"]),
                "ext": "mp4",
                "format_id": "hd",
                "preference": 1,
                "http_headers": headers,
            })

        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True)

        thumbnails = video.get("thumbnailUrl") or []
        if isinstance(thumbnails, str):
            thumbnails = [thumbnails]
        thumbnail = next(
            (urljoin(webpage_url, item) for item in thumbnails if item), None)
        if not thumbnail:
            thumbnail = self._og_search_thumbnail(webpage, default=None)

        return {
            "id": video_id,
            "title": title,
            "formats": formats,
            "webpage_url": webpage_url,
            "description": (
                video.get("description")
                or _og(webpage, "og:description")
                or self._og_search_description(webpage, default=None)
            ),
            "thumbnail": thumbnail,
            "duration": parse_duration(video.get("duration")),
            "upload_date": _upload_date(video.get("uploadDate")),
            "age_limit": 18,
            "categories": (
                _label_anchors(webpage, "Categories", "/categories/")
                or _data_layer_list(webpage, "categories")),
            "tags": (
                _label_anchors(webpage, "Tags", "/tags/")
                or _data_layer_list(webpage, "tags")),
            "cast": (
                _label_anchors(webpage, "Models", "/models/")
                or _data_layer_list(webpage, "models")),
        }

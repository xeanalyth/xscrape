#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""yt-dlp extractor plugin for kingtwinks.com.

King Twinks scene pages carry a direct signed MP4 source in the HTML5
``<video>`` element and a poster image, with the title in the page heading.
"""

from __future__ import annotations

import datetime as _dt
import html as _html
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["KingTwinksIE"]

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
RELATIVE_DATE_RE = re.compile(
    r"\b(\d+|a|an|one)\s+(second|minute|hour|day|week|month|year)s?\s+ago\b",
    re.I)


def _clean(value):
    if value is None:
        return None
    text = re.sub(r"<[^>]+>", " ", str(value))
    return " ".join(_html.unescape(text).split()).strip() or None


def _attr(tag, name):
    match = re.search(
        r"(?<![\w-])%s\s*=\s*([\"'])(.*?)\1" % re.escape(name),
        tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _title(webpage, video_id):
    match = re.search(r"<h1\b[^>]*>(.*?)</h1>", webpage or "", re.S | re.I)
    if match:
        text = _clean(match.group(1))
        if text:
            return text
    match = re.search(r"<title\b[^>]*>(.*?)</title>", webpage or "",
                      re.S | re.I)
    if match:
        text = _clean(match.group(1))
        if text:
            text = re.sub(r"\s+at\s+King\s+Twinks.*$", "", text,
                          flags=re.I).strip()
            if text:
                return text
    return "King Twinks gallery %s" % video_id


def _poster(webpage, webpage_url):
    for tag in re.findall(r"<video\b[^>]*>", webpage or "", re.I | re.S):
        poster = _attr(tag, "poster")
        if poster:
            return urljoin(webpage_url, poster)
    return None


def _media_urls(webpage, webpage_url):
    urls = []
    seen = set()
    for block in re.findall(r"<video\b.*?</video>", webpage or "",
                            re.S | re.I):
        for tag in re.findall(r"<source\b[^>]*>", block, re.I | re.S):
            src = _attr(tag, "src")
            if not src:
                continue
            url = urljoin(webpage_url, src)
            if url not in seen:
                seen.add(url)
                urls.append(url)
        video_tag = re.search(r"<video\b[^>]*>", block, re.I | re.S)
        if video_tag:
            src = _attr(video_tag.group(0), "src")
            if src:
                url = urljoin(webpage_url, src)
                if url not in seen:
                    seen.add(url)
                    urls.append(url)
    return urls


def _tags(webpage):
    tags = []
    seen = set()
    for href, text in re.findall(
            r'<a\b[^>]*href=["\'](/(?:category|search)/[^"\']+)["\'][^>]*>'
            r"(.*?)</a>", webpage or "", re.S | re.I):
        name = _clean(text)
        if not name:
            continue
        key = name.casefold()
        if key not in seen:
            seen.add(key)
            tags.append(name)
    return tags


def _cast(webpage):
    cast = []
    seen = set()
    for text in re.findall(
            r'<a\b[^>]*href=["\']/pornstar/[^"\']+["\'][^>]*>(.*?)</a>',
            webpage or "", re.S | re.I):
        name = _clean(text)
        if name:
            key = name.casefold()
            if key not in seen:
                seen.add(key)
                cast.append(name)
    return cast


def _upload_date(webpage, now=None):
    now = now or _dt.datetime.now()
    match = re.search(
        r"Added:\s*</span>\s*<span[^>]*>\s*([^<]+)", webpage or "",
        re.S | re.I)
    if not match:
        return None
    text = _clean(match.group(1)).casefold()
    if not text:
        return None
    relative = RELATIVE_DATE_RE.search(text)
    if not relative:
        return None
    amount_text, unit = relative.groups()
    amount = 1 if amount_text in {"a", "an", "one"} else int(amount_text)
    moments = {
        "second": _dt.timedelta(seconds=amount),
        "minute": _dt.timedelta(minutes=amount),
        "hour": _dt.timedelta(hours=amount),
        "day": _dt.timedelta(days=amount),
        "week": _dt.timedelta(weeks=amount),
        "month": _dt.timedelta(days=30 * amount),
        "year": _dt.timedelta(days=365 * amount),
    }
    return (now - moments[unit]).date().strftime("%Y%m%d")


class KingTwinksIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?kingtwinks\.com/view/"
        r"gallery-(?P<id>\d+)(?:-[^/?#]*)?\.html(?:[?#].*)?$"
    )
    _TESTS = [{
        "url": (
            "https://www.kingtwinks.com/view/"
            "gallery-1741021-busty-blonde-alexa-bold-in-a-lovely-"
            "bisexual-3some.html"
        ),
        "info_dict": {
            "id": "1741021",
            "title": "busty blonde Alexa bold In A lovely bisexual 3some",
            "ext": "mp4",
            "age_limit": 18,
        },
        "params": {"skip_download": True},
    }]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(
            url, video_id, headers={"User-Agent": USER_AGENT})
        title = _title(webpage, video_id)
        media_urls = _media_urls(webpage, url)
        if not media_urls:
            raise ExtractorError(
                "No downloadable video sources found on the page",
                expected=True)

        formats = []
        for media_url in media_urls:
            ext = determine_ext(media_url)
            if ext == "unknown_video":
                ext = "mp4"
            formats.append({
                "url": media_url,
                "ext": ext,
                "format_id": "source",
                "http_headers": {
                    "Referer": url,
                    "User-Agent": USER_AGENT,
                },
            })

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
        }
        thumbnail = _poster(webpage, url)
        if thumbnail:
            info["thumbnail"] = thumbnail
        upload_date = _upload_date(webpage)
        if upload_date:
            info["upload_date"] = upload_date
        tags = _tags(webpage)
        if tags:
            info["tags"] = tags
        cast = _cast(webpage)
        if cast:
            info["cast"] = cast
        return info

#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""yt-dlp extractor plugin for jizzbunker.com.

JizzBunker scene and embed pages carry a signed direct MP4 source in the
player script, a schema.org ``VideoObject`` JSON-LD block with duration and
upload date, a tag row and a poster image.  There is no bundled yt-dlp
extractor for the site.
"""

from __future__ import annotations

import html as _html
import json
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["JizzBunkerIE"]

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
SITE = "https://jizzbunker.com/"
_SITE_NOISE_RE = re.compile(
    r"\s*[|\-\u2013\u2014]\s*(?:www\.)?Jizz\s*Bunker(?:\.com)?\s*$", re.I)
ISO_DURATION_RE = re.compile(
    r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$",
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


def _meta(webpage, *keys):
    wanted = {key.casefold() for key in keys}
    for tag in re.findall(r"<meta\b[^>]*>", webpage or "", re.I | re.S):
        names = {
            (_attr(tag, "property") or "").casefold(),
            (_attr(tag, "name") or "").casefold(),
            (_attr(tag, "itemprop") or "").casefold(),
        }
        if names & wanted:
            value = _attr(tag, "content")
            if value:
                return value
    return None


def _video_object(webpage):
    for raw in re.findall(
            r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>'
            r"(.*?)</script>", webpage or "", re.S | re.I):
        try:
            data = json.loads(raw.strip())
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


def _title(webpage, info, video_id):
    candidates = []
    for pattern in (
            r'<h1\b[^>]*class=["\'][^"\']*vp-title[^"\']*["\'][^>]*>'
            r"(.*?)</h1>",
            r"<h1\b[^>]*>(.*?)</h1>"):
        match = re.search(pattern, webpage or "", re.S | re.I)
        if match:
            candidates.append(match.group(1))
            break
    candidates.extend([
        info.get("name"),
        _meta(webpage, "og:title", "twitter:title"),
        re.search(r"<title\b[^>]*>(.*?)</title>",
                  webpage or "", re.S | re.I).group(1)
        if re.search(r"<title\b[^>]*>(.*?)</title>",
                     webpage or "", re.S | re.I) else None,
    ])
    for candidate in candidates:
        text = _clean(candidate)
        if not text:
            continue
        previous = None
        while previous != text:
            previous = text
            text = _SITE_NOISE_RE.sub("", text).strip()
        if text:
            return text
    return "JizzBunker video %s" % video_id


def _duration(value):
    text = _clean(value)
    if not text:
        return None
    match = ISO_DURATION_RE.match(text)
    if not match or not any(match.groups()):
        return None
    days, hours, minutes, seconds = match.groups()
    total = (
        int(days or 0) * 86400 + int(hours or 0) * 3600
        + int(minutes or 0) * 60 + float(seconds or 0))
    return int(total) or None


def _upload_date(webpage, info):
    for key in ("uploadDate", "datePublished"):
        match = re.search(r"(\d{4})-(\d{2})-(\d{2})",
                          _clean(info.get(key)) or "")
        if match:
            return "".join(match.groups())
    raw_date = _meta(webpage, "uploadDate", "article:published_time",
                     "video:release_date")
    match = re.search(r"(\d{4})-(\d{2})-(\d{2})", raw_date or "")
    return "".join(match.groups()) if match else None


def _thumbnail(webpage, info, base=SITE):
    for key in ("og:image", "twitter:image"):
        value = _meta(webpage, key)
        if value:
            return urljoin(base, value)
    if info.get("thumbnailUrl"):
        return urljoin(base, _clean(info.get("thumbnailUrl")))
    match = re.search(
        r"splashUrl\s*=\s*[\"']([^\"']+)[\"']", webpage or "", re.I)
    if match:
        value = match.group(1).replace("\\/", "/")
        return urljoin(base, _html.unescape(value))
    return None


def _media_urls(webpage, base=SITE):
    urls = []
    seen = set()
    patterns = (
        r"sources\.push\(\s*\{[^{}]*?\bsrc\s*:\s*[\"']([^\"']+)[\"']",
        r"<source\b[^>]*>",
    )
    for match in re.finditer(patterns[0], webpage or "", re.I | re.S):
        value = _html.unescape(match.group(1)).replace("\\/", "/")
        url = urljoin(base, value)
        if url not in seen:
            seen.add(url)
            urls.append(url)
    if urls:
        return urls
    for tag in re.findall(r"<source\b[^>]*>", webpage or "", re.I | re.S):
        value = _attr(tag, "src")
        if not value:
            continue
        url = urljoin(base, _html.unescape(value))
        if url not in seen:
            seen.add(url)
            urls.append(url)
    for tag in re.findall(r"<video\b[^>]*>", webpage or "", re.I | re.S):
        value = _attr(tag, "src")
        if not value:
            continue
        url = urljoin(base, _html.unescape(value))
        if url not in seen:
            seen.add(url)
            urls.append(url)
    return urls


def _tags(webpage):
    tags = []
    seen = set()
    for tag in re.findall(
            r'<a\b[^>]*class=["\'][^"\']*\btag-row__item\b[^"\']*["\'][^>]*>'
            r"(.*?)</a>", webpage or "", re.S | re.I):
        name = _clean(tag)
        if not name:
            continue
        key = name.casefold()
        if key not in seen:
            seen.add(key)
            tags.append(name)
    return tags


class JizzBunkerIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?jizzbunker(?:2)?\.com/"
        r"(?:[a-z]{2}/)?(?:embed/)?"
        r"(?P<id>\d+)"
        r"(?:/[^/?#]+\.html)?/?(?:[?#].*)?$"
    )
    _TESTS = [{
        "url": (
            "https://jizzbunker.com/2014445/"
            "bisexual-orgy-with-victoria-pure-and-nicole-sweet.html"
        ),
        "info_dict": {
            "id": "2014445",
            "title": (
                "bisexual orgy with victoria pure and nicole sweet"),
            "ext": "mp4",
            "age_limit": 18,
        },
        "params": {"skip_download": True},
    }]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        parsed_url = urllib.parse.urlsplit(url)
        base = f"{parsed_url.scheme or 'https'}://{parsed_url.netloc}/"
        webpage = self._download_webpage(
            url, video_id, headers={"User-Agent": USER_AGENT})
        info = _video_object(webpage)
        title = _title(webpage, info, video_id)
        media_urls = _media_urls(webpage, base)
        if not media_urls:
            raise ExtractorError(
                "No downloadable video sources found on the page",
                expected=True)

        formats = []
        for index, media_url in enumerate(media_urls, 1):
            ext = determine_ext(media_url)
            if not re.search(
                    r"\.(?:mp4|webm|mkv|m4v|mov|flv|ts)(?:$|[?#])",
                    media_url, re.I):
                ext = "mp4"
            formats.append({
                "url": media_url,
                "ext": ext,
                "format_id": "source" if len(media_urls) == 1 else
                "source-%d" % index,
                "http_headers": {
                    "Referer": url,
                    "User-Agent": USER_AGENT,
                },
            })

        result = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
        }
        duration = _duration(info.get("duration"))
        if duration:
            result["duration"] = duration
        thumbnail = _thumbnail(webpage, info, base)
        if thumbnail:
            result["thumbnail"] = thumbnail
        upload_date = _upload_date(webpage, info)
        if upload_date:
            result["upload_date"] = upload_date
        tags = _tags(webpage)
        if tags:
            result["tags"] = tags
        return result

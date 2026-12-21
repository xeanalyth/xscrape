"""yt-dlp extractor plugin for gay.bingo.

Gay.Bingo scene and embed pages expose metadata in a hidden ``videoInfo`` JSON
input plus schema.org microdata, and carry a signed HLS master playlist in the
HTML5 player.  There is no bundled yt-dlp extractor for the site.
"""

from __future__ import annotations

import datetime as _dt
import html as _html
import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["GayBingoIE"]

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
SITE = "https://gay.bingo/"
_SITE_NOISE_RE = re.compile(
    r"\s*[-–—|]\s*(?:www\.)?gay\.?bingo\s*$", re.I)


def _clean(value):
    if value is None:
        return None
    text = re.sub(r"<[^>]+>", " ", str(value))
    return " ".join(_html.unescape(text).split()).strip() or None


def _attr(tag, name):
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1",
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


def _video_info(webpage):
    for tag in re.findall(r"<input\b[^>]*>", webpage or "", re.I | re.S):
        if (_attr(tag, "ref") or "").casefold() != "videoinfo":
            continue
        raw = _attr(tag, "value")
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict):
            return data
    return {}


def _canonical(webpage, fallback):
    for tag in re.findall(r"<link\b[^>]*>", webpage or "", re.I | re.S):
        if "canonical" in (_attr(tag, "rel") or "").casefold().split():
            href = _attr(tag, "href")
            if href:
                return urljoin(fallback, href)
    return fallback


def _title(webpage, info, video_id):
    candidates = []
    h1 = re.search(
        r'<h1\b[^>]*class=["\'][^"\']*player-actions__title[^"\']*["\'][^>]*>'
        r'(.*?)</h1>', webpage or "", re.S | re.I)
    if h1:
        candidates.append(h1.group(1))
    candidates.extend([
        info.get("title"),
        _meta(webpage, "og:title", "name"),
        _meta(webpage, "title"),
    ])
    for candidate in candidates:
        text = _clean(candidate)
        if not text:
            continue
        previous = None
        while previous != text:
            previous = text
            text = _SITE_NOISE_RE.sub("", text).strip()
        text = re.sub(r"(?i)^Video:\s*", "", text).strip()
        if text:
            return text
    return f"Gay.Bingo video {video_id}"


def _duration(value):
    if isinstance(value, (int, float)) and value > 0:
        return int(value)
    text = str(value or "").strip()
    if not text:
        return None
    match = re.fullmatch(
        r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?"
        r"(?:(\d+(?:\.\d+)?)S)?)?", text, re.I)
    if match and any(match.groups()):
        days, hours, minutes, seconds = match.groups()
        total = (
            int(days or 0) * 86400 + int(hours or 0) * 3600
            + int(minutes or 0) * 60 + float(seconds or 0))
        return int(total) or None
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total or None
    return None


def _upload_date(webpage, info):
    raw_date = _meta(webpage, "uploadDate")
    created = info.get("created")
    if isinstance(created, dict):
        seconds = created.get("seconds")
    else:
        seconds = created if isinstance(created, (int, float)) else None
    if seconds is not None:
        try:
            date = _dt.datetime.fromtimestamp(
                float(seconds), tz=_dt.timezone.utc)
            return date.strftime("%Y%m%d")
        except (OverflowError, OSError, ValueError):
            pass
    match = re.search(r"(\d{4})-(\d{2})-(\d{2})", str(raw_date or ""))
    if match:
        return "".join(match.groups())
    return None


def _thumbnail(webpage, info):
    for key in ("thumbnail", "thumbnailUrl", "og:image", "twitter:image"):
        value = _meta(webpage, key)
        if value:
            return urljoin(SITE, value)
    for tag in re.findall(r"<app-player\b[^>]*>", webpage or "", re.I | re.S):
        poster = _attr(tag, "poster")
        if poster:
            return urljoin(SITE, poster)
    for tag in re.findall(r"<video\b[^>]*>", webpage or "", re.I | re.S):
        poster = _attr(tag, "poster")
        if poster:
            return urljoin(SITE, poster)
    return None


def _media_urls(webpage):
    urls = []
    for tag in re.findall(r"<source\b[^>]*>", webpage or "", re.I | re.S):
        value = _attr(tag, "src")
        if value:
            urls.append(urljoin(SITE, _html.unescape(value)))
    for attr in ("href", "content"):
        for value in re.findall(
                rf'itemprop=["\']contentUrl["\'][^>]*\b{attr}=["\']([^"\']+)',
                webpage or "", re.I):
            urls.append(urljoin(SITE, _html.unescape(value)))
        for value in re.findall(
                rf'\b{attr}=["\']([^"\']+)["\'][^>]*itemprop=["\']contentUrl',
                webpage or "", re.I):
            urls.append(urljoin(SITE, _html.unescape(value)))
    result = []
    seen = set()
    for url in urls:
        if url and url not in seen:
            seen.add(url)
            result.append(url)
    return result


def _tags(info):
    values = []
    for item in info.get("tags") or []:
        if isinstance(item, dict):
            item = item.get("title") or item.get("name")
        name = _clean(item)
        if name and name not in values:
            values.append(name)
    for item in info.get("categories") or []:
        if isinstance(item, dict):
            item = item.get("title") or item.get("name")
        name = _clean(item)
        if name and name not in values:
            values.append(name)
    return values


class GayBingoIE(InfoExtractor):
    IE_NAME = "gaybingo"
    IE_DESC = "Gay.Bingo scene pages"
    _VALID_URL = (
        r"https?://(?:[a-z]{2}\.)?(?:www\.)?gay\.bingo/"
        r"(?:video|embed)/(?P<id>\d+)(?:[/?#]|$)"
    )
    _TESTS = [
        {
            "url": "https://gay.bingo/video/2834755",
            "info_dict": {
                "id": "2834755",
                "title": (
                    "Tino bisexual teens, 18 year old first time, "
                    "erste mal bi"),
                "duration": 395,
                "upload_date": "20210916",
                "age_limit": 18,
                "ext": "mp4",
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://gay.bingo/embed/2834755",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(
            url, video_id,
            headers={
                "User-Agent": USER_AGENT,
                "Referer": SITE,
            })
        info = _video_info(webpage)
        page_url = _canonical(webpage, url)
        title = _title(webpage, info, video_id)
        headers = {
            "User-Agent": USER_AGENT,
            "Referer": page_url,
        }

        formats = []
        media_urls = _media_urls(webpage)
        if not media_urls:
            raise ExtractorError(
                "No video sources found on the Gay.Bingo scene page",
                expected=True)
        for media_url in media_urls:
            ext = determine_ext(media_url.split("?", 1)[0])
            if ext in ("m3u8", "") and (
                    ext == "m3u8" or ".m3u8" in media_url
                    or "mpegurl" in media_url.casefold()):
                entries = self._extract_m3u8_formats(
                    media_url, video_id, "mp4",
                    entry_protocol="m3u8_native", m3u8_id="hls",
                    headers=headers, fatal=False)
                for entry in entries or []:
                    entry.setdefault("http_headers", {}).update(headers)
                    formats.append(entry)
            else:
                formats.append({
                    "url": media_url,
                    "format_id": ext or "source",
                    "ext": "mp4" if ext == "unknown_video" else ext,
                    "http_headers": dict(headers),
                })
        if not formats:
            raise ExtractorError(
                "No downloadable video files found on the page",
                expected=True)

        result = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": page_url,
        }
        thumbnail = _thumbnail(webpage, info)
        if thumbnail:
            result["thumbnail"] = thumbnail
        duration = _duration(info.get("duration"))
        if duration is None:
            duration = _duration(_meta(webpage, "duration"))
        if duration:
            result["duration"] = duration
        upload_date = _upload_date(webpage, info)
        if upload_date:
            result["upload_date"] = upload_date
        tags = _tags(info)
        if tags:
            result["tags"] = tags
        return result

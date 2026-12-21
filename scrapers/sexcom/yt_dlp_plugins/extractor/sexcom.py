"""yt-dlp extractor plugin for sex.com.

Sex.com scene pages are Next.js pages.  The server-rendered schema.org
``VideoObject`` and the React flight payload provide the title, duration,
upload date, thumbnail and HLS master playlist.  The flight payload also
embeds short-lived CloudFront signed cookies (``CloudFront-Key-Pair-Id``,
``CloudFront-Signature`` and ``CloudFront-Policy``) for ``videos2.sex.com``;
those cookies must be sent with the HLS manifest and segment requests.

There is no bundled yt-dlp extractor for sex.com, so this plugin is the only
IE for the site.
"""

from __future__ import annotations

import html as _html
import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext

__all__ = ["SexComIE"]

_SITE = "https://www.sex.com"
_VIDEOS = "https://videos2.sex.com"
_FLIGHT_RE = re.compile(
    r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', re.S)
_ISO_DURATION_RE = re.compile(
    r"^P(?:(\d+)Y)?(?:(\d+)M)?(?:(\d+)D)?"
    r"(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$",
    re.I)
_CLOUDFRONT_KEYS = (
    "CloudFront-Key-Pair-Id",
    "CloudFront-Signature",
    "CloudFront-Policy",
)


def _clean_text(value):
    if value is None:
        return None
    text = _html.unescape(str(value))
    text = re.sub(r"<[^>]+>", " ", text)
    return " ".join(text.split()).strip() or None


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
        }
        if names & wanted:
            content = _attr(tag, "content")
            if content:
                return content
    return None


def _flight_text(webpage):
    parts = []
    for match in _FLIGHT_RE.finditer(webpage or ""):
        try:
            value = json.loads(match.group(1))
        except ValueError:
            continue
        if isinstance(value, str):
            parts.append(value)
    return "".join(parts)


def _json_at(text, start):
    if start < 0 or start >= len(text) or text[start] not in "{[":
        return None
    try:
        value, _end = json.JSONDecoder().raw_decode(text, start)
    except ValueError:
        return None
    return value


def _objects_after_key(flight, key):
    pattern = re.compile(r'"' + re.escape(key) + r'"\s*:\s*\{')
    for match in pattern.finditer(flight or ""):
        start = flight.find("{", match.start())
        value = _json_at(flight, start)
        if isinstance(value, dict):
            yield value


def _video_object(flight, video_id=None):
    fallback = {}
    for obj in _objects_after_key(flight, "video"):
        if not obj.get("title") or obj.get("id") is None:
            continue
        if video_id is not None and str(obj.get("id")) == str(video_id):
            return obj
        if not fallback:
            fallback = obj
    return fallback


def _video_details(flight):
    for obj in _objects_after_key(flight, "videoDetails"):
        if isinstance(obj.get("tags"), list):
            return obj
    return {}


def _json_ld(webpage):
    for match in re.finditer(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            webpage or "", re.S | re.I):
        try:
            data = json.loads(match.group(1).strip())
        except ValueError:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            nodes = item.get("@graph") if isinstance(item.get("@graph"), list) else [item]
            for node in nodes:
                if not isinstance(node, dict):
                    continue
                kinds = node.get("@type")
                kinds = kinds if isinstance(kinds, list) else [kinds]
                if any(str(kind or "").casefold() == "videoobject"
                       for kind in kinds):
                    return node
    return {}


def _cloudfront_cookies(flight):
    for obj in _objects_after_key(flight, "cookies"):
        if all(isinstance(obj.get(key), str) and obj.get(key)
               for key in _CLOUDFRONT_KEYS):
            return "; ".join(f"{key}={obj[key]}" for key in _CLOUDFRONT_KEYS)
    return None


def _iso_duration(value):
    if isinstance(value, (int, float)) and value > 0:
        return int(value)
    match = _ISO_DURATION_RE.match(str(value or "").strip())
    if not match:
        return None
    _years, _months, days, hours, minutes, seconds = match.groups()
    total = (
        int(days or 0) * 86400 + int(hours or 0) * 3600
        + int(minutes or 0) * 60 + int(float(seconds or 0)))
    return total or None


def _upload_date(value):
    digits = re.sub(r"[^0-9]", "", str(value or ""))[:8]
    return digits if len(digits) == 8 else None


def _absolute(value):
    text = _clean_text(value)
    if not text:
        return None
    if text.startswith("//"):
        return "https:" + text
    if text.startswith("/"):
        return _SITE + text
    return text


def _scene_image(video, ld, webpage, video_id):
    thumbnail = ld.get("thumbnailUrl")
    if isinstance(thumbnail, list):
        thumbnail = thumbnail[0] if thumbnail else None
    for candidate in (
            thumbnail,
            _meta(webpage, "og:image", "twitter:image")):
        url = _absolute(candidate)
        if url:
            return url
    poster = _clean_text(video.get("posterImage"))
    if poster and video_id:
        return (
            f"https://images.sxccdn.com/videos/{video_id}/908/"
            f"{poster}.jpeg")
    return None


def _canonical(webpage, fallback):
    for tag in re.findall(r"<link\b[^>]*>", webpage or "", re.I | re.S):
        if "canonical" in (_attr(tag, "rel") or "").casefold().split():
            href = _attr(tag, "href")
            if href:
                return _absolute(href) or fallback
    return fallback


def _hls_urls(webpage, video, ld, video_id):
    urls = []
    content_url = _absolute(ld.get("contentUrl"))
    if content_url:
        urls.append(content_url)
    base = _absolute(video.get("preview")) or (
        f"{_VIDEOS}/{video_id}/" if video_id else f"{_VIDEOS}/")
    if not base.endswith("/"):
        base = base.rsplit("/", 1)[0] + "/"
    for source in video.get("sources") or []:
        if not isinstance(source, dict):
            continue
        src = _clean_text(source.get("src"))
        if not src:
            continue
        kind = str(source.get("type") or "").casefold()
        if src.endswith(".m3u8") or "mpegurl" in kind or kind == "hls":
            urls.append(_absolute(src) if src.startswith(("http://", "https://"))
                        else base + src.lstrip("/"))
    for match in re.finditer(
            r"<source\b[^>]*\bsrc=[\"']([^\"']+\.m3u8[^\"']*)[\"']",
            webpage or "", re.I | re.S):
        urls.append(_absolute(_html.unescape(match.group(1))))
    seen = set()
    result = []
    for url in urls:
        if url and url not in seen:
            seen.add(url)
            result.append(url)
    return result


class SexComIE(InfoExtractor):
    IE_NAME = "sexcom"
    IE_DESC = "Sex.com scene pages"
    _VALID_URL = (
        r"https?://(?:www\.)?sex\.com/"
        r"(?:[a-z]{2}(?:-[a-z]{2})?/)?videos/(?P<id>\d+)"
        r"(?:/[^?#]*)?/?(?:[?#].*)?$"
    )
    _TESTS = [
        {
            "url": "https://www.sex.com/en/videos/748202",
            "info_dict": {
                "id": "748202",
                "title": (
                    "Nataly Engages in a Wild Threesome Featuring "
                    "Double Penetration"),
                "duration": 354,
                "upload_date": "20250128",
                "thumbnail": (
                    "https://images.sxccdn.com/videos/748202/908/"
                    "thumbnail.0000064.jpg.jpeg"),
                "age_limit": 18,
                "ext": "mp4",
            },
            "params": {"skip_download": True},
        },
    ]

    def _real_extract(self, url):
        match = self._match_valid_url(url)
        video_id = match.group("id")
        webpage = self._download_webpage(
            url, video_id,
            headers={
                "Referer": _SITE + "/",
                "Accept-Language": "en-US,en;q=0.9",
            })
        flight = _flight_text(webpage)
        ld = _json_ld(webpage)
        video = _video_object(flight, video_id)
        details = _video_details(flight)

        title = _clean_text(ld.get("name")) or _clean_text(video.get("title"))
        if not title:
            title = _clean_text(_meta(webpage, "og:title", "twitter:title"))
        if title:
            title = re.sub(r"(?i)\s*\|\s*Sex\.com\s*$", "", title).strip()
        title = title or f"Video {video_id}"

        thumbnail = _scene_image(video, ld, webpage, video_id)
        duration = video.get("durationSec")
        if not isinstance(duration, int) or duration <= 0:
            duration = _iso_duration(ld.get("duration"))
        upload_date = (
            _upload_date(video.get("publishedAt"))
            or _upload_date(ld.get("uploadDate")))
        description = _clean_text(ld.get("description"))

        cast = []
        actors = ld.get("actor")
        if isinstance(actors, dict):
            actors = [actors]
        for actor in actors or []:
            if isinstance(actor, dict):
                name = _clean_text(actor.get("name"))
                if name and name not in cast:
                    cast.append(name)
        tags = []
        for tag in details.get("tags") or []:
            if isinstance(tag, dict):
                name = _clean_text(tag.get("name"))
                if name and name not in tags:
                    tags.append(name)

        cookie = _cloudfront_cookies(flight)
        headers = {"Referer": _canonical(webpage, url)}
        if cookie:
            headers["Cookie"] = cookie

        formats = []
        for manifest in _hls_urls(webpage, video, ld, video_id):
            hls_formats = self._extract_m3u8_formats(
                manifest, video_id, "mp4", entry_protocol="m3u8_native",
                m3u8_id="hls", headers=headers, fatal=False)
            for entry in hls_formats or []:
                entry.setdefault("http_headers", {}).update(headers)
                formats.append(entry)

        if not formats:
            preview = _absolute(video.get("preview"))
            if preview:
                self.report_warning(
                    "Only extracting the preview clip; the full HLS stream "
                    "could not be read", video_id)
                formats.append({
                    "url": preview,
                    "format_id": "preview",
                    "ext": determine_ext(preview) or "mp4",
                    "format_note": "Preview clip",
                    "http_headers": headers,
                })
        if not formats:
            raise ExtractorError(
                "No video sources found on the Sex.com scene page",
                expected=True)

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": _canonical(webpage, url),
        }
        if thumbnail:
            info["thumbnail"] = thumbnail
        if duration:
            info["duration"] = duration
        if upload_date:
            info["upload_date"] = upload_date
        if description:
            info["description"] = description
        if cast:
            info["cast"] = cast
        if tags:
            info["tags"] = tags
        return info

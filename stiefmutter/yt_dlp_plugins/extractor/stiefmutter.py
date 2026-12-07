"""Local yt-dlp extractor for stiefmutter.com.

Stiefmutter is a white-label Aylo/YouPorn tube.  Its watch pages use the same
``playervars`` / ``mediaDefinitions`` player as YouPorn, but the media
definitions are ``remote``: the browser first requests
``/media/hls/?s=...`` or ``/media/mp4/?s=...`` and receives a JSON array of
signed HLS/MP4 URLs.  This plugin follows that indirection and exposes all
available qualities.

Current URL forms::

    https://www.stiefmutter.com/watch/<id>/
    https://en.stiefmutter.com/watch/<id>/
    https://www.stiefmutter.com/embed/<id>/

The ``en.`` host is the English language alias.  A slug after the id is not a
valid Stiefmutter page (it returns 404), although the extractor accepts one and
ignores it for resilience.
"""

from __future__ import annotations

import html
import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    url_or_none,
)

__all__ = ["StiefmutterIE"]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_ACCEPT = (
    "text/html,application/xhtml+xml,application/xml;q=0.9,"
    "application/json;q=0.8,*/*;q=0.7"
)
_SITE_SUFFIX_RE = re.compile(
    r"(?i)\s*(?:\||-|–|—|at)\s*stiefmutter(?:\.com)?\s*$")
_DATA_IMAGE_RE = re.compile(r"^data:", re.IGNORECASE)


def _clean_text(value):
    text = re.sub(r"(?is)<br\s*/?>", "\n", str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+([,.;:!?])", r"\1", html.unescape(text))
    return " ".join(text.split())


def _match(text, pattern, flags=re.S | re.I):
    match = re.search(pattern, text, flags)
    return match.group(1) if match else None


def _attr(tag, name):
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag or "",
        re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _first_tag(text, name):
    match = re.search(rf"<{re.escape(name)}\b[^>]*>", text or "", re.S | re.I)
    return match.group(0) if match else None


def _anchors(block):
    for match in re.finditer(r"<a\b([^>]*)>(.*?)</a>", block or "", re.S | re.I):
        attrs = match.group(1)
        href = _attr(attrs, "href") or ""
        if href:
            yield href, _clean_text(match.group(2))


def _absolute_url(value, base="https://www.stiefmutter.com/"):
    text = html.unescape(str(value or "")).strip()
    if not text or _DATA_IMAGE_RE.match(text):
        return None
    if text.startswith("//"):
        text = "https:" + text
    from urllib.parse import urljoin
    return urljoin(base, text)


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


def _watch_block(webpage):
    start = webpage.find('id="watch-container"')
    if start == -1:
        return ""
    start = webpage.rfind("<", 0, start) if start else start
    ends = []
    for marker in ('id="feature_tabs"', 'id="relatedVideosWrapper"'):
        pos = webpage.find(marker, start)
        if pos != -1:
            ends.append(pos)
    end = min(ends) if ends else len(webpage)
    return webpage[start:end]


def _uploader_block(block):
    start = block.find('class="video-uploaderInfoWrapper"')
    if start == -1:
        return ""
    start = block.rfind("<", 0, start) if start else start
    ends = []
    for marker in ("suggestPornstarTemplate", 'id="feature_tabs"'):
        pos = block.find(marker, start)
        if pos != -1:
            ends.append(pos)
    end = min(ends) if ends else len(block)
    return block[start:end]


def parse_playervars(webpage):
    match = re.search(r"\bplayervars\s*:\s*", webpage)
    if not match:
        raise ExtractorError(
            "Stiefmutter player configuration (playervars) was not found; "
            "the page may be unavailable or geo-blocked", expected=True)
    try:
        data, _end = json.JSONDecoder().raw_decode(
            webpage[match.end():].lstrip())
    except json.JSONDecodeError as exc:
        raise ExtractorError(
            f"Could not parse Stiefmutter playervars: {exc}", expected=True)
    if not isinstance(data, dict):
        raise ExtractorError("Stiefmutter playervars was not an object")
    return data


def parse_json_ld(webpage):
    found = {}
    for match in re.finditer(
            r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>'
            r"(.*?)</script>",
            webpage, re.S | re.I):
        raw = html.unescape(match.group(1)).strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            graph = item.get("@graph")
            if isinstance(graph, list):
                items.extend(graph)
            if item.get("@type") in ("VideoObject", "ImageObject"):
                if item.get("@type") == "VideoObject" or not found:
                    found = item
    return found if isinstance(found, dict) else {}


def _parse_iso_duration(value):
    text = str(value or "").strip()
    match = re.fullmatch(
        r"P(?:(?P<days>\d+)D)?T?"
        r"(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?"
        r"(?:(?P<seconds>\d+(?:\.\d+)?)S)?",
        text, re.I)
    if not match:
        return None
    parts = {key: float(val or 0) for key, val in match.groupdict().items()}
    total = (
        parts["days"] * 86400 + parts["hours"] * 3600
        + parts["minutes"] * 60 + parts["seconds"])
    return int(total) if total else None


_MONTHS = {
    "jan": 1, "january": 1, "januar": 1,
    "feb": 2, "february": 2, "februar": 2,
    "mar": 3, "march": 3, "märz": 3, "maerz": 3,
    "apr": 4, "april": 4,
    "may": 5, "mai": 5,
    "jun": 6, "june": 6, "juni": 6,
    "jul": 7, "july": 7, "juli": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "oktober": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12, "dezember": 12,
}


def parse_date(value):
    text = _clean_text(value)
    if not text:
        return None
    match = re.search(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)", text)
    if match:
        return "-".join(match.groups())
    match = re.search(
        r"(?i)\b(" + "|".join(_MONTHS) + r")\.?\s+(\d{1,2}),?\s+(\d{4})\b",
        text)
    if match:
        return f"{int(match.group(3)):04d}-{_MONTHS[match.group(1).casefold()]:02d}-{int(match.group(2)):02d}"
    match = re.search(
        r"(?i)\b(\d{1,2})\.?\s*(" + "|".join(_MONTHS) + r")\.?\s+(\d{4})\b",
        text)
    if match:
        return f"{int(match.group(3)):04d}-{_MONTHS[match.group(2).casefold()]:02d}-{int(match.group(1)):02d}"
    return None


def _scene_uploader(block):
    uploader_block = _uploader_block(block)
    if not uploader_block:
        return None
    match = re.search(
        r'<div[^>]*class="[^"]*\bsubmitByLink\b[^"]*"[^>]*>'
        r"\s*<a\b([^>]*)>(.*?)</a>",
        uploader_block, re.S | re.I)
    if not match:
        return None
    href = _attr(match.group(1), "href")
    name = _clean_text(match.group(2))
    if not href or not name:
        return None
    path = href.split("?", 1)[0]
    return {
        "kind": "studio" if path.startswith("/channel/") else "performer",
        "name": name,
        "url": _absolute_url(href),
    }


def _scene_performers(block, uploader):
    people = []
    if uploader and uploader.get("kind") == "performer":
        people.append((uploader["name"], uploader.get("url")))
    for href, text in _anchors(block):
        path = href.split("?", 1)[0]
        if text and (path.startswith("/pornstar/")
                     or path.startswith("/amateur/")):
            absolute = _absolute_url(href)
            if absolute:
                people.append((text, absolute))
    seen = set()
    result = []
    for name, absolute in people:
        name = re.sub(r"[\s,;]+$", "", name).strip()
        key = name.casefold()
        if name and key not in seen:
            seen.add(key)
            result.append({"name": name, "url": absolute})
    return result


def _scene_tags(block):
    categories, tags = [], []
    for href, text in _anchors(block):
        path = href.split("?", 1)[0]
        if not text:
            continue
        if path.startswith("/category/"):
            categories.append(text)
        elif path.startswith("/porntags/"):
            tags.append(text)
    return _dedupe(categories), _dedupe(tags)


def _scene_details(block):
    for pattern in (
            r'<div[^>]*class="[^"]*\bvideo-description\b[^"]*"[^>]*>(.*?)</div>',
            r'<div[^>]*id=["\']videoDescription["\'][^>]*>(.*?)</div>',
            r'<div[^>]*class="[^"]*\bvideoDescription\b[^"]*"[^>]*>(.*?)</div>'):
        text = _clean_text(_match(block, pattern))
        if text:
            return text
    return None


def _is_seo_description(value):
    text = (value or "").strip().casefold()
    return (
        not text
        or "stiefmutter.com" in text
        or "online on stiefmutter" in text
        or "guarda " in text and " online su " in text
        or text.startswith("watch ")
    )


class StiefmutterIE(InfoExtractor):
    IE_NAME = "stiefmutter"
    _VALID_URL = r"""(?x)
        https?://(?:(?:www|en|m)\.)?stiefmutter\.com/
        (?:watch|embed)/(?P<id>\d+)
        (?:/(?P<display_id>[^/?#&]+))?/?(?:[#?]|$)
    """
    _TESTS = [{
        "url": "https://en.stiefmutter.com/watch/285441231/",
        "info_dict": {
            "id": "285441231",
            "ext": "mp4",
            "title": "TouchMyWife - Mature Housewives LOVE Black Guys - Compilation",
            "duration": 1182,
            "upload_date": "20260929",
            "age_limit": 18,
            "channel": "TouchMyWife",
            "cast": ["Brickzilla", "Jonathan Jordan", "Mandy Rhea",
                     "Syren De Mer"],
            "categories": ["Amateur", "Big Dick", "Big Tits", "Brunette",
                           "Compilation", "HD", "Interracial", "MILF"],
            "thumbnail": r"re:^https?://pix-cdn77\.ypncdn\.com/",
        },
        "params": {"skip_download": True},
    }, {
        "url": "https://en.stiefmutter.com/embed/285441231/",
        "only_matching": True,
    }, {
        "url": "https://www.stiefmutter.com/watch/285441231/",
        "only_matching": True,
    }, {
        "url": "https://stiefmutter.com/watch/285441231/",
        "only_matching": True,
    }]

    def _watch_url(self, url, video_id):
        from urllib.parse import urlsplit
        hostname = (urlsplit(url).hostname or "").casefold()
        host = "en.stiefmutter.com" if hostname.startswith("en.") \
            else "www.stiefmutter.com"
        return f"https://{host}/watch/{video_id}/"

    def _formats_from_definitions(self, definitions, video_id, watch_url):
        formats = []
        for definition in definitions:
            if not isinstance(definition, dict):
                continue
            stream_type = definition.get("format")
            info_url = url_or_none(definition.get("videoUrl"))
            if not stream_type or not info_url:
                continue
            data = self._download_json(
                info_url, video_id,
                note=f"Downloading {stream_type} info JSON",
                fatal=False,
                headers={
                    "Referer": watch_url,
                    "User-Agent": _USER_AGENT,
                },
            )
            if not isinstance(data, list):
                continue
            for item in data:
                if not isinstance(item, dict):
                    continue
                video_url = url_or_none(item.get("videoUrl"))
                if not video_url:
                    continue
                quality = int_or_none(item.get("quality"))
                if stream_type == "hls":
                    hls_formats = self._extract_m3u8_formats(
                        video_url, video_id, "mp4",
                        m3u8_id=f"hls-{quality}" if quality else "hls",
                        fatal=False,
                        headers={
                            "Referer": watch_url,
                            "User-Agent": _USER_AGENT,
                        },
                    )
                    formats.extend(hls_formats)
                else:
                    fmt = {
                        "url": video_url,
                        "format_id": (
                            f"{stream_type}-{quality}p" if quality
                            else stream_type),
                        "ext": determine_ext(video_url, "mp4"),
                        "http_headers": {
                            "Referer": watch_url,
                            "User-Agent": _USER_AGENT,
                        },
                    }
                    if quality:
                        fmt["height"] = quality
                        fmt["format_note"] = f"{quality}p"
                    formats.append(fmt)
        return formats

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group("id")
        display_id = mobj.groupdict().get("display_id")
        watch_url = self._watch_url(url, video_id)

        webpage = self._download_webpage(
            watch_url, video_id,
            note="Downloading video page",
            headers={
                "User-Agent": _USER_AGENT,
                "Accept": _ACCEPT,
                "Accept-Language": "en-US,en;q=0.9",
                "Referer": "https://www.stiefmutter.com/",
            },
        )
        if 'id="watch-container"' not in webpage:
            raise ExtractorError(
                "Stiefmutter returned the homepage instead of the video. The "
                "video may be unavailable, or the site is geo-blocked in this "
                "region; configure a proxy for yt-dlp.", expected=True)

        player = parse_playervars(webpage)
        json_ld = parse_json_ld(webpage)
        block = _watch_block(webpage) or webpage

        title = _clean_text(_match(
            block,
            r'<h1[^>]*class="[^"]*\bvideoTitle\b[^"]*"[^>]*>(.*?)</h1>'))
        title = title or _clean_text(json_ld.get("name"))
        title = title or self._og_search_title(webpage, default=None)
        title = title or _clean_text(player.get("video_title"))
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)
        title = _SITE_SUFFIX_RE.sub("", title).strip()

        thumbnail = (
            url_or_none(player.get("image_url"))
            or url_or_none(json_ld.get("thumbnailUrl")
                           or json_ld.get("thumbnail"))
            or self._og_search_thumbnail(webpage, default=None)
        )

        duration = int_or_none(player.get("video_duration"))
        if duration is None:
            duration = _parse_iso_duration(json_ld.get("duration"))
        if duration is None:
            duration = int_or_none(self._html_search_meta(
                "video:duration", webpage, "duration", fatal=False))

        upload_date = parse_date(
            json_ld.get("uploadDate") or json_ld.get("datePublished"))
        if upload_date:
            upload_date = upload_date.replace("-", "")

        uploader_info = _scene_uploader(block)
        performers = _scene_performers(block, uploader_info)
        categories, tag_names = _scene_tags(block)

        details = _scene_details(block)
        if _is_seo_description(details):
            details = None
        if not details:
            description = self._og_search_description(webpage, default=None)
            if not _is_seo_description(description):
                details = description

        formats = self._formats_from_definitions(
            player.get("mediaDefinitions") or [], video_id, watch_url)
        if not formats:
            raise ExtractorError(
                "No downloadable video formats found", expected=True)

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": watch_url,
            "cast": [person["name"] for person in performers],
            "categories": categories,
            "tags": _dedupe(categories + tag_names),
        }
        if display_id:
            info["display_id"] = display_id
        if thumbnail:
            info["thumbnail"] = thumbnail
        if duration is not None:
            info["duration"] = duration
        if upload_date:
            info["upload_date"] = upload_date
        if details:
            info["description"] = details
        if uploader_info:
            info["uploader"] = uploader_info["name"]
            info["uploader_url"] = uploader_info.get("url")
            if uploader_info.get("kind") == "studio":
                info["channel"] = uploader_info["name"]
                info["channel_url"] = uploader_info.get("url")
        return info

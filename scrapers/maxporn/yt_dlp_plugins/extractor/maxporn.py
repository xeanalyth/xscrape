"""yt-dlp extractor plugin for max.porn.

Scene pages publish a schema.org ``VideoObject`` JSON-LD block plus
``<source>`` tags for the free MP4 renditions.  Embed URLs resolve through the
canonical link on the embed page to the full scene page.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/maxporn
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/maxporn/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["MaxPornIE"]


def _clean_text(value):
    if value is None:
        return None
    text = re.sub(r"<[^>]+>", " ", str(value))
    return re.sub(r"\s+", " ", _html.unescape(text)).strip() or None


def _parse_duration(value):
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value) or None
    text = str(value).strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        try:
            for part in text.split(":"):
                total = total * 60 + int(part)
            return total or None
        except ValueError:
            return None
    if text.upper().startswith("P"):
        match = re.fullmatch(
            r"P(?:(\d+(?:\.\d+)?)D)?T?"
            r"(?:(\d+(?:\.\d+)?)H)?(?:(\d+(?:\.\d+)?)M)?"
            r"(?:(\d+(?:\.\d+)?)S)?",
            text, re.I)
        if match and any(match.groups()):
            days, hours, minutes, seconds = (
                float(part or 0) for part in match.groups())
            total = days * 86400 + hours * 3600 + minutes * 60 + seconds
            return int(total) or None
    return None


def _upload_date(value):
    match = re.search(
        r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", str(value or ""))
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}{int(month):02d}{int(day):02d}"


def _ld_objects(webpage):
    objects = []
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>", webpage or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip(), strict=False)
        except (ValueError, TypeError):
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            graph = item.get("@graph")
            if isinstance(graph, list):
                objects.extend(
                    entry for entry in graph if isinstance(entry, dict))
            objects.append(item)
    return objects


def _ld_video(webpage):
    for item in _ld_objects(webpage):
        value = item.get("@type")
        types = value if isinstance(value, list) else [value]
        if any(str(entry or "").casefold() == "videoobject"
               for entry in types):
            return item
    return {}


def _meta(webpage, key):
    wanted = key.casefold()
    for match in re.finditer(r"<meta\b([^>]+)>", webpage or "", re.I):
        attrs = match.group(1)
        name = re.search(
            r"\b(?:property|name)\s*=\s*[\"']([^\"']+)[\"']", attrs, re.I)
        if not name or name.group(1).casefold() != wanted:
            continue
        content = re.search(
            r"\bcontent\s*=\s*[\"']([^\"']*)[\"']", attrs, re.I)
        if content and _clean_text(content.group(1)):
            return _clean_text(content.group(1))
    return None


def _attr(tag, name):
    match = re.search(
        r"(?<![\w-])" + re.escape(name)
        + r"\s*=\s*([\"'])(.*?)\1", tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _canonical(webpage, fallback):
    for tag in re.findall(r"<link\b[^>]*>", webpage or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urljoin(fallback, href)
    for meta in re.finditer(r"<meta\b([^>]+)>", webpage or "", re.I):
        attrs = meta.group(1)
        name = re.search(
            r"\b(?:property|name)\s*=\s*[\"']og:url[\"']", attrs, re.I)
        if name:
            content = re.search(
                r"\bcontent\s*=\s*[\"']([^\"']*)[\"']", attrs, re.I)
            if content and content.group(1).strip():
                return urljoin(fallback, _html.unescape(content.group(1)))
    return fallback


def _h1_title(webpage):
    match = re.search(
        r"<h1\b[^>]*class=[\"'][^\"']*\btitle\b[^\"']*[\"'][^>]*>"
        r"(.*?)</h1>", webpage or "", re.S | re.I)
    if not match:
        match = re.search(r"<h1\b[^>]*>(.*?)</h1>", webpage or "", re.S | re.I)
    return _clean_text(match.group(1)) if match else None


def _height_from(*values):
    for value in values:
        if not value:
            continue
        match = re.search(r"(\d{3,4})\s*p", str(value), re.I)
        if match:
            return int(match.group(1))
    return None


def _is_video_url(url):
    return bool(re.match(
        r"^https?://(?:www\.)?max\.porn/videos/\d+/[^/?#]+/?", url or "",
        re.I))


class MaxPornIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?max\.porn/"
        r"(?:videos|embed)/(?P<id>\d+)(?:/[^/?#]*)?/?(?:[?#].*)?$"
    )
    _TESTS = [
        {
            "url": (
                "https://max.porn/videos/621030/"
                "glamorous-monika-may-hot-milf-movie-metart-x/"
            ),
            "info_dict": {
                "id": "621030",
                "title": (
                    "Intense Orgasm film with gorgeous Monika May "
                    "from MetArt X"
                ),
                "ext": "mp4",
                "duration": 506,
                "upload_date": "20250809",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://max.porn/embed/621030",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        webpage_url = _canonical(webpage, url)
        video = _ld_video(webpage)

        if not video:
            target = _canonical(webpage, "")
            if not target:
                match = re.search(
                    r"window\.location(?:\.href)?\s*=\s*['\"]([^'\"]+)['\"]",
                    webpage, re.I)
                if match:
                    target = urljoin(url, _html.unescape(match.group(1)))
            if target and _is_video_url(target) and target != url:
                webpage_url = target
                webpage = self._download_webpage(target, video_id)
                video = _ld_video(webpage)

        if not video:
            raise ExtractorError(
                "Unable to find VideoObject metadata", expected=True)

        title = _h1_title(webpage)
        if not title:
            title = _clean_text(video.get("name"))
        if not title:
            title = self._og_search_title(webpage, default=None)
        if not title:
            title = f"Video {video_id}"

        formats = []
        seen = set()

        def add_format(raw_url, label=None, format_id=None):
            if not raw_url or str(raw_url).startswith(
                    ("data:", "blob:", "javascript:")):
                return
            format_url = urljoin(webpage_url, _html.unescape(str(raw_url)))
            if not format_url.startswith(("http://", "https://")):
                return
            if format_url in seen:
                return
            seen.add(format_url)
            ext = determine_ext(format_url, default_ext="mp4")
            if ext == "unknown_video":
                ext = "mp4"
            height = _height_from(label, format_url)
            fmt = {
                "url": format_url,
                "ext": ext,
                "format_id": format_id or (f"{height}p" if height else "source"),
                "http_headers": {"Referer": webpage_url},
            }
            if height:
                fmt["height"] = height
            if label:
                fmt["format_note"] = label
            formats.append(fmt)

        for tag in re.findall(r"<source\b[^>]*>", webpage, re.I):
            label = _attr(tag, "label") or _attr(tag, "title")
            raw_url = _attr(tag, "src")
            add_format(raw_url, label=label)

        content = video.get("contentUrl")
        content_urls = content if isinstance(content, list) else [content]
        for raw_url in content_urls:
            if isinstance(raw_url, str):
                add_format(raw_url, label="source")

        if not formats:
            raise ExtractorError(
                "No downloadable video files found on the page", expected=True)

        thumbnail = None
        thumbs = video.get("thumbnailUrl")
        if isinstance(thumbs, list) and thumbs:
            thumbnail = _clean_text(thumbs[0])
        elif isinstance(thumbs, str):
            thumbnail = _clean_text(thumbs)
        if not thumbnail:
            thumbnail = _meta(webpage, "og:image")
        if thumbnail:
            thumbnail = urljoin(webpage_url, thumbnail)

        actors = video.get("actor")
        if not isinstance(actors, list):
            actors = [actors] if actors else []
        cast = []
        seen_cast = set()
        for actor in actors:
            name = (_clean_text(actor.get("name"))
                    if isinstance(actor, dict) else _clean_text(actor))
            if name and name.casefold() not in seen_cast:
                seen_cast.add(name.casefold())
                cast.append(name)

        keywords = video.get("keywords")
        if isinstance(keywords, str):
            keywords = [part.strip() for part in keywords.split(",")]
        tags = []
        seen_tags = set()
        for keyword in keywords or []:
            name = _clean_text(keyword)
            if name and name.casefold() not in seen_tags:
                seen_tags.add(name.casefold())
                tags.append(name)

        description = _clean_text(video.get("description"))
        title_variants = {
            re.sub(r"\W+", " ", value).strip().casefold()
            for value in (
                title,
                _clean_text(video.get("name")),
                self._og_search_title(webpage, default=None),
                _meta(webpage, "og:description"),
            )
            if value
        }
        if description and re.sub(
                r"\W+", " ", description).strip().casefold() in title_variants:
            description = None

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": webpage_url,
        }
        if thumbnail:
            info["thumbnail"] = thumbnail
        duration = _parse_duration(video.get("duration"))
        if not duration:
            duration = _parse_duration(_meta(webpage, "og:duration"))
        if duration:
            info["duration"] = duration
        upload_date = _upload_date(video.get("uploadDate"))
        if upload_date:
            info["upload_date"] = upload_date
        if description:
            info["description"] = description
        if cast:
            info["cast"] = cast
        if tags:
            info["tags"] = tags
        return info

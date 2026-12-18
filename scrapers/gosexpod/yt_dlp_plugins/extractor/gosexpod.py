"""yt-dlp extractor plugin for gosexpod.com.

gosexpod.com publishes a schema.org ``VideoObject`` JSON-LD block on every
scene page and places the signed MP4 sources in the HTML5 ``<video>`` element.
The JSON-LD block supplies the title, description, duration, upload date,
actors, keywords and thumbnail; the visible details block adds linked
categories and tags.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/gosexpod
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/gosexpod/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import json
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["GosexPodIE"]

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
SITE_NOISE_RE = re.compile(
    r"\s*[-–—|]\s*(?:gosexpod(?:\.com)?(?:\s+tube)?|best\s+.*?xxx\s+videos?"
    r"|free\s+daily.*)\s*$",
    re.IGNORECASE,
)


def _clean_text(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", _html.unescape(str(value))).strip() or None


def _strip_tags(value):
    text = re.sub(r"(?i)<br\s*/?>", " ", str(value or ""))
    return _clean_text(re.sub(r"<[^>]+>", "", text))


def _attr(tag, name):
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1",
        tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _parse_duration(value):
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return int(value) or None
    text = str(value).strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    if text.startswith("P") or re.fullmatch(r"T(?:\d+[HMS])+", text):
        match = re.fullmatch(
            r"(?:P(?:(\d+)D)?)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?",
            text, re.I)
        if match and any(match.groups()):
            days, hours, minutes, seconds = match.groups()
            total = (int(days or 0) * 86400 + int(hours or 0) * 3600
                     + int(minutes or 0) * 60 + float(seconds or 0))
            return int(total) or None
    if ":" in text:
        total = 0
        try:
            for part in text.split(":"):
                total = total * 60 + int(part)
            return total or None
        except ValueError:
            return None
    match = re.match(r"(\d+)\s*min", text, re.I)
    if match:
        return int(match.group(1)) * 60
    return None


def _upload_date(value):
    text = str(value or "")
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}{int(month):02d}{int(day):02d}"


def _dedupe(values):
    out = []
    seen = set()
    for value in values:
        name = _clean_text(value)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            out.append(name)
    return out


def _ld_graph(webpage):
    objects = []
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
            webpage or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip())
        except (ValueError, TypeError):
            continue
        if isinstance(data, list):
            objects.extend(item for item in data if isinstance(item, dict))
        elif isinstance(data, dict):
            graph = data.get("@graph")
            if isinstance(graph, list):
                objects.extend(item for item in graph if isinstance(item, dict))
            objects.append(data)
    return objects


def _typed(graph, type_name):
    wanted = type_name.casefold()
    return [
        item for item in graph
        if str(item.get("@type", "")).casefold() == wanted
    ]


def _canonical(webpage, fallback):
    for tag in re.findall(r"<link\b[^>]*>", webpage or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urljoin(fallback, href)
    return fallback


def _clean_title(value):
    text = _clean_text(value) or ""
    previous = None
    while previous != text:
        previous = text
        text = SITE_NOISE_RE.sub("", text).strip()
    text = re.sub(r"\s*[-–—|]\s*$", "", text).strip()
    return text or None


def _detail_description(webpage, video):
    raw = re.search(
        r'<p\b[^>]*class=["\'][^"\']*example2[^"\']*["\'][^>]*>(.*?)</p>',
        webpage or "", re.S | re.I)
    if raw:
        value = raw.group(1)
        value = re.sub(
            r'<span\b[^>]*class=["\'][^"\']*full_description_more_less[^"\']*["\'][^>]*>.*?</span>',
            "", value, flags=re.S | re.I)
        text = _strip_tags(value)
        if text:
            return text
    text = _clean_text(video.get("description"))
    if not text:
        return None
    text = re.sub(r"^Watch\s+", "", text, flags=re.I)
    text = re.sub(
        r"\s*[-–—]?\s*Gosexpod\.com Tube\b.*$", "", text, flags=re.I).strip()
    return text or None


def _detail_field(webpage, label):
    pattern = (
        rf'<span\b[^>]*class=["\'][^"\']*video-details__title[^"\']*["\'][^>]*>'
        rf'\s*{re.escape(label)}\s*:?\s*</span>\s*'
        r'<span\b[^>]*class=["\'][^"\']*video-details__text[^"\']*["\'][^>]*>'
        r'(.*?)</span>')
    match = re.search(pattern, webpage or "", re.S | re.I)
    return _strip_tags(match.group(1)) if match else None


def _detail_links(webpage):
    performers = []
    categories = []
    tags = []
    pattern = (
        r'<a\b(?=[^>]*class=["\'][^"\']*\btag\b[^"\']*["\'])'
        r'[^>]*\bhref=["\']([^"\']+)["\'][^>]*>(.*?)</a>'
    )
    for href, inner in re.findall(pattern, webpage or "", re.S | re.I):
        name = _strip_tags(inner)
        if not name:
            continue
        if "indexpornstars.php" in href:
            performers.append(name)
        elif "indexcat.php" in href:
            categories.append(name)
        elif "indextags.php" in href:
            tags.append(name)
    return _dedupe(performers), _dedupe(categories), _dedupe(tags)


def _keyword_names(video):
    keywords = video.get("keywords")
    if isinstance(keywords, list):
        return _dedupe(str(item) for item in keywords)
    return _dedupe(
        part.strip() for part in str(keywords or "").split(",") if part.strip())


def _sources(webpage):
    formats = []
    seen = set()
    for tag in re.findall(r"<source\b[^>]*>", webpage or "", re.I):
        raw_url = _attr(tag, "src")
        if not raw_url:
            continue
        url = urljoin("https://www.gosexpod.com/", raw_url)
        if not url.startswith(("http://", "https://")) or url in seen:
            continue
        seen.add(url)
        title = _attr(tag, "title") or ""
        height = None
        match = re.search(r"(\d{3,4})p", title, re.I)
        if match:
            height = int(match.group(1))
        ext = determine_ext(url)
        if ext == "unknown_video":
            ext = "mp4"
        fmt = {
            "url": url,
            "ext": ext,
            "format_id": title or (f"{height}p" if height else ext),
            "http_headers": {
                "Referer": "https://www.gosexpod.com/",
                "User-Agent": USER_AGENT,
            },
        }
        if height:
            fmt["height"] = height
        formats.append(fmt)
    return formats


class GosexPodIE(InfoExtractor):
    IE_NAME = "gosexpod"
    _VALID_URL = (
        r"https?://(?:www\.)?gosexpod\.com/videos/"
        r"(?:[^/?#]+-)?(?P<id>\d+)\.html(?:[?#].*)?$"
    )
    _TESTS = [
        {
            "url": (
                "https://www.gosexpod.com/videos/"
                "Magical-feet-Emma-Mae-and-her-groovy-foot-rub--22784.html"
            ),
            "info_dict": {
                "id": "22784",
                "title": "Magical feet Emma Mae and her groovy foot rub",
                "ext": "mp4",
                "duration": 199,
                "upload_date": "20100914",
                "age_limit": 18,
                "cast": ["Emma Mae"],
            },
            "params": {"skip_download": True},
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        webpage_url = _canonical(webpage, url)
        graph = _ld_graph(webpage)

        videos = _typed(graph, "VideoObject")
        if not videos:
            raise ExtractorError(
                "Unable to find VideoObject metadata", expected=True)
        video = videos[0]

        title = _clean_title(_strip_tags(self._html_search_regex(
            r"<h1\b[^>]*>(.*?)</h1>", webpage, "title", default=None)))
        if not title:
            title = _clean_title(video.get("name"))
        if not title:
            title = f"Video {video_id}"

        formats = _sources(webpage)
        if not formats:
            content = video.get("contentUrl")
            urls = content if isinstance(content, list) else [content]
            for raw in urls:
                if not isinstance(raw, str) or not raw.strip():
                    continue
                format_url = urljoin(webpage_url, raw)
                if not format_url.startswith(("http://", "https://")):
                    continue
                ext = determine_ext(format_url)
                if ext == "unknown_video":
                    ext = "mp4"
                formats.append({
                    "url": format_url,
                    "ext": ext,
                    "format_id": "source",
                    "http_headers": {
                        "Referer": webpage_url,
                        "User-Agent": USER_AGENT,
                    },
                })
        if not formats:
            raise ExtractorError(
                "No downloadable video files found on the page", expected=True)
        for fmt in formats:
            fmt["http_headers"]["Referer"] = webpage_url

        thumbnail = None
        thumbs = video.get("thumbnailUrl")
        if isinstance(thumbs, list) and thumbs:
            thumbnail = _clean_text(thumbs[0])
        elif isinstance(thumbs, str):
            thumbnail = _clean_text(thumbs)
        if not thumbnail:
            video_tag = re.search(r"<video\b[^>]*>", webpage, re.I)
            if video_tag:
                thumbnail = _attr(video_tag.group(0), "poster")
        if thumbnail:
            thumbnail = urljoin(webpage_url, thumbnail)

        actors = video.get("actor")
        if isinstance(actors, dict):
            actors = [actors]
        cast = []
        for actor in actors or []:
            if isinstance(actor, dict):
                actor = actor.get("name") or actor.get("@id")
            name = _clean_text(actor)
            if name:
                cast.append(name)
        detail_cast, categories, detail_tags = _detail_links(webpage)
        cast = _dedupe(list(cast) + detail_cast)
        cast_keys = {name.casefold() for name in cast}
        tags = [tag for tag in _dedupe(
            detail_tags + _keyword_names(video))
            if tag.casefold() not in cast_keys]

        description = _detail_description(webpage, video)
        uploader = _detail_field(webpage, "Site") or _detail_field(
            webpage, "Network")

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": webpage_url,
        }
        if description:
            info["description"] = description
        if uploader:
            info["uploader"] = uploader
        duration = _parse_duration(video.get("duration"))
        if duration:
            info["duration"] = duration
        upload_date = _upload_date(video.get("uploadDate"))
        if upload_date:
            info["upload_date"] = upload_date
        if thumbnail:
            info["thumbnail"] = thumbnail
        if cast:
            info["cast"] = cast
        if categories:
            info["categories"] = categories
        if tags:
            info["tags"] = tags
        return info

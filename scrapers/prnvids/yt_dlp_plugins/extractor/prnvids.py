"""yt-dlp extractor plugin for prnvids.com.

PRNVIDS pages carry schema.org VideoObject microdata. Most scenes embed an
external player (xHamster, PornHub, ...), so this extractor resolves to the
embed URL and lets yt-dlp's normal extractor handle it. If a page exposes a
direct MP4/M3U8 source, that is used instead.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/prnvids
    ln -s "$PWD/yt_dlp_plugins" \
        ~/.config/yt-dlp/plugins/prnvids/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["PrnVidsIE"]


def _clean_text(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", _html.unescape(str(value))).strip() or None


def _parse_duration(value):
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return int(value) or None
    text = str(value).strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    if text.startswith("P"):
        match = re.fullmatch(
            r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?",
            text, re.I)
        if match:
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
    return None


def _upload_date(value):
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", str(value or ""))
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


def _attr(tag, name):
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1",
        tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _itemprop(article, name):
    found = None
    for tag in re.findall(r"<meta\b[^>]*>", article or "", re.I | re.S):
        if (_attr(tag, "itemprop") or "").casefold() == name.casefold():
            value = _attr(tag, "content")
            if value:
                found = value
    return found


def _main_article(webpage):
    match = re.search(
        r"<article\b((?=[^>]*(?:itemprop=[\"']video[\"']|"
        r"itemtype=[\"']https?://schema\.org/VideoObject[\"']))[^>]*)>"
        r"(.*?)</article>",
        webpage or "", re.S | re.I)
    return match.groups() if match else (None, "")


def _canonical(webpage, fallback):
    for tag in re.findall(r"<link\b[^>]*>", webpage or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = re.search(r"\bhref\s*=\s*[\"']([^\"']+)[\"']", tag, re.I)
            if href:
                return urljoin(fallback, href.group(1))
    return fallback


def _term_names(attrs, prefix):
    names = []
    for value in re.findall(
            rf"(?<![\w-]){re.escape(prefix)}-([A-Za-z0-9]+(?:-[A-Za-z0-9]+)*)",
            attrs or "", re.I):
        if value.casefold() in {"post", "format", "video", "icon"}:
            continue
        names.append(value.replace("-", " ").title())
    return _dedupe(names)


class PrnVidsIE(InfoExtractor):
    IE_NAME = "prnvids"
    _VALID_URL = (
        r"https?://(?:www\.)?prnvids\.com/"
        r"(?P<id>(?!page/|feed/|comments/|wp-)[^/?#]+/[^/?#]+)/?"
        r"(?:[?#].*)?$"
    )
    _TESTS = [
        {
            "url": (
                "https://prnvids.com/anal-intercourse/"
                "he-is-fucking-my-ass-close-up-cum-in-my-ass/"
            ),
            "info_dict": {
                "id": "112344",
                "title": "He is fucking my ass close up Cum in my ass",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        webpage_url = _canonical(webpage, url)
        attrs, article = _main_article(webpage)
        if attrs is None:
            raise ExtractorError(
                "Unable to find VideoObject microdata", expected=True)

        post_id = _match_post_id(attrs) or video_id
        title = _clean_text(_itemprop(article, "name"))
        if not title:
            title = self._og_search_title(webpage, default=None)
        if not title:
            title = f"Video {video_id}"

        embed = _clean_text(_itemprop(article, "embedURL"))
        if embed:
            embed = urljoin(webpage_url, embed)
            ext = determine_ext(embed)
            if ext in {"mp4", "m3u8"}:
                formats = [{
                    "url": embed,
                    "ext": ext,
                    "format_id": "source",
                    "http_headers": {"Referer": webpage_url},
                }]
                if ext == "m3u8":
                    formats = self._extract_m3u8_formats(
                        embed, video_id, "mp4", m3u8_id="hls",
                        fatal=False)
                info = {
                    "id": post_id,
                    "title": title,
                    "formats": formats,
                    "age_limit": 18,
                    "webpage_url": webpage_url,
                }
                thumbnail = _clean_text(_itemprop(article, "thumbnailUrl"))
                if thumbnail:
                    info["thumbnail"] = urljoin(webpage_url, thumbnail)
                duration = _parse_duration(_itemprop(article, "duration"))
                if duration:
                    info["duration"] = duration
                upload_date = _upload_date(_itemprop(article, "uploadDate"))
                if upload_date:
                    info["upload_date"] = upload_date
                description = _clean_text(_itemprop(article, "description"))
                if description and description.casefold() != title.casefold():
                    info["description"] = description
                tags = _dedupe(
                    _term_names(attrs, "category") + _term_names(attrs, "tag"))
                if tags:
                    info["tags"] = tags
                cast = _term_names(attrs, "actors")
                if cast:
                    info["cast"] = cast
                return info
            # External player: let yt-dlp's normal extractor handle it while
            # keeping this page's metadata.
            return self.url_result(
                embed, video_id=post_id, video_title=title,
                url_transparent=True)

        sources = []
        content = _itemprop(article, "contentUrl")
        if content:
            sources.append(content)
        for match in re.finditer(
                r"<(?:video|source)\b[^>]*\bsrc=['\"]([^'\"]+)['\"]",
                article, re.I):
            sources.append(_html.unescape(match.group(1)))
        formats = []
        seen = set()
        for raw in sources:
            format_url = urljoin(webpage_url, raw)
            if not format_url.startswith(("http://", "https://")):
                continue
            if format_url in seen:
                continue
            seen.add(format_url)
            ext = determine_ext(format_url) or "mp4"
            formats.append({
                "url": format_url,
                "ext": ext,
                "format_id": "source",
                "http_headers": {"Referer": webpage_url},
            })
        if not formats:
            raise ExtractorError(
                "No embed URL or downloadable source found", expected=True)

        info = {
            "id": post_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": webpage_url,
        }
        thumbnail = _clean_text(_itemprop(article, "thumbnailUrl"))
        if thumbnail:
            info["thumbnail"] = urljoin(webpage_url, thumbnail)
        duration = _parse_duration(_itemprop(article, "duration"))
        if duration:
            info["duration"] = duration
        upload_date = _upload_date(_itemprop(article, "uploadDate"))
        if upload_date:
            info["upload_date"] = upload_date
        description = _clean_text(_itemprop(article, "description"))
        if description and description.casefold() != title.casefold():
            info["description"] = description
        tags = _dedupe(_term_names(attrs, "category") + _term_names(attrs, "tag"))
        if tags:
            info["tags"] = tags
        cast = _term_names(attrs, "actors")
        if cast:
            info["cast"] = cast
        return info


def _match_post_id(attrs):
    match = re.search(r"\bpost-(\d+)\b", attrs or "")
    return match.group(1) if match else None

"""yt-dlp extractor plugin for playvids.com.

PlayVids pages carry a schema.org ``VideoObject`` block, an HLS ``<source>``
in the player and the numeric video ID on the rating button.  The site's
``/v-alt/<id>`` endpoint returns the direct MP4 renditions for that ID, which
the page player uses when HLS is unavailable.

This plugin replaces yt-dlp's bundled ``PlayVidsIE``, which still looks for
``<video data-id="...">`` markup that the site no longer renders, so downloads
failed with ``Unable to extract short video ID`` (yt-dlp 2026.12.12 at the
time of writing).

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/playvids
    ln -s "$PWD/yt_dlp_plugins" \
        ~/.config/yt-dlp/plugins/playvids/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import json
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    url_or_none,
)

__all__ = ["PlayVidsIE"]


def _clean_text(value):
    if value is None:
        return None
    text = re.sub(r"<[^>]+>", " ", str(value))
    return " ".join(_html.unescape(text).split()).strip() or None


def _attr(tag, name):
    match = re.search(
        r"(?<![\w-])%s\s*=\s*([\"'])(.*?)\1" % re.escape(name),
        tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _og(webpage, prop):
    for tag in re.findall(r"<meta\b[^>]*>", webpage or "", re.I | re.S):
        if (_attr(tag, "property") or _attr(tag, "name") or "").casefold() == prop.casefold():
            value = _attr(tag, "content")
            if value:
                return value
    return None


def _first_group(webpage, pattern):
    match = re.search(pattern, webpage or "", re.S | re.I)
    return _clean_text(match.group(1)) if match else None


def _first_tag(webpage, pattern):
    match = re.search(pattern, webpage or "", re.S | re.I)
    return match.group(0) if match else ""


def _canonical(webpage, fallback):
    for tag in re.findall(r"<link\b[^>]*>", webpage or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urllib.parse.urljoin(fallback, _html.unescape(href))
    return fallback


def _video_object(webpage):
    for raw in re.findall(
            r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>'
            r"(.*?)</script>", webpage or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip())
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
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value) or None
    text = _clean_text(value)
    if not text:
        return None
    if text.isdigit():
        return int(text) or None
    match = re.fullmatch(
        r"P?(?:(?P<days>\d+)D)?T?(?:(?P<hours>\d+)H)?"
        r"(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+(?:\.\d+)?)S)?",
        text, re.I)
    if not match:
        return None
    parts = match.groupdict()
    if not any(parts.values()):
        return None
    return int(
        float(parts["days"] or 0) * 86400
        + float(parts["hours"] or 0) * 3600
        + float(parts["minutes"] or 0) * 60
        + float(parts["seconds"] or 0)) or None


def _detail_block(webpage):
    match = re.search(
        r'<div\b[^>]*class=["\'][^"\']*\bdetail-(?:video-)?block\b'
        r'[^"\']*["\'][^>]*>(.*?)</div>',
        webpage or "", re.S | re.I)
    return match.group(1) if match else ""


def _anchors(markup):
    result = []
    for attrs, body in re.findall(
            r"<a\b([^>]*)>(.*?)</a>", markup or "", re.S | re.I):
        href = _attr(attrs, "href")
        if not href:
            continue
        result.append((urllib.parse.urljoin(
            "https://www.playvids.com/", _html.unescape(href)),
            _clean_text(body)))
    return result


def _is_performer_href(href):
    path = urllib.parse.urlsplit(href).path
    return "/pornstar/" in path or path.startswith("/pornstar/")


def _is_channel_href(href):
    parts = urllib.parse.urlsplit(href)
    segments = [part for part in parts.path.split("/") if part]
    if segments and len(segments[0]) == 2 and segments[0].isalpha():
        segments = segments[1:]
    if not segments:
        return False
    if segments[0].casefold() == "channel" and len(segments) >= 2:
        return True
    return len(segments) == 2 and segments[1].casefold() == "free"


def _is_uploader_href(href):
    segments = [part for part in urllib.parse.urlsplit(href).path.split("/")
                if part]
    if segments and len(segments[0]) == 2 and segments[0].isalpha():
        segments = segments[1:]
    return bool(segments and segments[0].casefold() == "u")


def _detail_lists(webpage):
    performers = []
    categories = []
    tags = []
    seen_performers = set()
    seen_categories = set()
    seen_tags = set()
    for row in re.findall(
            r"<li\b[^>]*>(.*?)</li>", _detail_block(webpage), re.S | re.I):
        for href, name in _anchors(row):
            if not name:
                continue
            if _is_performer_href(href):
                key = name.casefold()
                if key not in seen_performers:
                    seen_performers.add(key)
                    performers.append(name)
                continue
            if _is_channel_href(href) or _is_uploader_href(href):
                continue
            key = name.casefold()
            if key not in seen_tags:
                seen_tags.add(key)
                tags.append(name)
            if "/category/" in urllib.parse.urlsplit(href).path:
                if key not in seen_categories:
                    seen_categories.add(key)
                    categories.append(name)
    return performers, categories, tags


def _scene_description(webpage):
    paragraph = re.search(
        r"<p\b[^>]*>(.*?)</p>", _detail_block(webpage), re.S | re.I)
    if not paragraph:
        return None
    return _clean_text(paragraph.group(1))


def _scene_uploader(webpage):
    for match in re.finditer(
            r'<h2\b[^>]*class=["\'][^"\']*\btitle-chanel\b[^"\']*["\']'
            r'[^>]*>\s*<a\b([^>]*)>(.*?)</a>',
            webpage or "", re.S | re.I):
        name = _clean_text(match.group(2))
        if name:
            return name
    return None


class PlayVidsIE(InfoExtractor):
    IE_NAME = "playvids"
    _VALID_URL = r"""(?ix)
        https?://(?:www\.)?playvids\.com/
        (?:[a-z]{2}/)?
        (?:
            (?:embed|v)/
            |
            (?!(?:pornstar|pornstars|channel|channels|category|categories|
                  tgs|u|videos|account|advertise|contact-us|privacy|terms|
                  copyright|faq|gayporn|trending-porn)(?:[/?#]|$))
        )
        (?P<id>[A-Za-z0-9_-]{8,12})
        (?!/(?:free)(?:[/?#]|$))
        (?:/(?:vf/|pc/|sv/)?[^/?#]+)?
        /?(?:[?#].*)?$
    """

    def _real_extract(self, url):
        display_id = self._match_id(url)
        webpage = self._download_webpage(url, display_id, expected_status=429)
        if ("Rate Limit Exceeded" in webpage
                or "too many requests from you" in webpage
                or "crsu-page" in webpage):
            raise ExtractorError(
                "PlayVids rate limited the request with a captcha. Wait a "
                "while, or pass the captcha in a browser and provide cookies.",
                expected=True)

        if "/embed/" in urllib.parse.urlsplit(url).path:
            canonical = _canonical(webpage, url)
            if canonical != url and "/embed/" not in urllib.parse.urlsplit(
                    canonical).path:
                canonical_id = self._match_id(canonical) or display_id
                webpage = self._download_webpage(
                    canonical, canonical_id, expected_status=429)
                if ("Rate Limit Exceeded" in webpage
                        or "too many requests from you" in webpage):
                    raise ExtractorError(
                        "PlayVids rate limited the request with a captcha.",
                        expected=True)
                url = canonical
                display_id = canonical_id

        rating_block = _first_tag(
            webpage, r'<div\b[^>]*class=["\'][^"\']*\brating-video\b[^"\']*["\']'
                     r'[^>]*>.*?</div>')
        video_id = (
            _first_group(rating_block, r'\bdata-item=["\'](\d+)["\']')
            or _first_group(webpage, r'\bdata-item=["\'](\d+)["\']')
            or _first_group(
                webpage, r"get_related_videos/(\d+)")
            or display_id)

        formats = []
        seen = {}
        sources = None
        try:
            sources = self._download_json(
                f"https://www.playvids.com/v-alt/{video_id}", video_id,
                note="Downloading list of source files", fatal=False)
        except ExtractorError:
            sources = None
        if isinstance(sources, dict):
            for key, value in sources.items():
                if not isinstance(value, str):
                    continue
                source_url = url_or_none(value)
                if not source_url:
                    continue
                height = None
                match = re.fullmatch(r"data-src(\d{3,4})", key)
                if match:
                    height = int_or_none(match.group(1))
                elif key not in ("src", "data-src"):
                    continue
                if source_url in seen:
                    existing = seen[source_url]
                    if height and (not existing.get("height")
                                   or height > existing["height"]):
                        existing["height"] = height
                        existing["format_id"] = f"mp4-{height}"
                    continue

                entry = {
                    "url": source_url,
                    "http_headers": {"Referer": url},
                }
                ext = determine_ext(source_url, None)
                if ext:
                    entry["ext"] = ext
                if height:
                    entry["height"] = height
                    entry["format_id"] = f"mp4-{height}"
                else:
                    entry["format_id"] = "mp4"
                seen[source_url] = entry
                formats.append(entry)

        for source_html in re.findall(
                r"<source\b[^>]*\bsrc=[\"']([^\"']+)[\"']",
                webpage, re.S | re.I):
            source_url = url_or_none(_html.unescape(source_html))
            if not source_url or source_url in seen:
                continue
            entry = {
                "url": source_url,
                "format_id": "hls",
                "http_headers": {"Referer": url},
            }
            ext = determine_ext(source_url, None)
            if ext:
                entry["ext"] = ext
            seen[source_url] = entry
            formats.append(entry)

        if not formats:
            raise ExtractorError(
                "No downloadable source found", expected=True)

        info = self._search_json_ld(
            webpage, video_id, expected_type="VideoObject", default={})
        info.pop("url", None)
        info.setdefault("thumbnail", _og(webpage, "og:image"))
        if info.get("thumbnail") is None:
            thumbnail = _first_group(
                webpage, r"posterImage\s*:\s*['\"]([^'\"]+)['\"]")
            if thumbnail:
                info["thumbnail"] = thumbnail

        title = _clean_text(_first_group(webpage, r"<h1\b[^>]*>(.*?)</h1>"))
        if not title:
            title = _clean_text(info.get("title") or info.get("name") or "")
            title = re.sub(r",\s*[^,]+$", "", title).strip()
        if not title:
            title = self._generic_title(url)

        details = _scene_description(webpage)
        if not details:
            details = _clean_text(info.get("description"))
        performers, categories, tags = _detail_lists(webpage)
        uploader = _scene_uploader(webpage)

        view_count = info.get("view_count")
        if view_count is None:
            view_count = int_or_none(_first_group(
                webpage, r'"interactionCount"\s*:\s*"(\d+)"'))

        duration = _duration(info.get("duration")) or _duration(
            _video_object(webpage).get("duration"))

        return {
            "id": video_id,
            "display_id": display_id,
            "title": title,
            "description": details,
            "thumbnail": info.get("thumbnail") or _og(webpage, "og:image"),
            "timestamp": info.get("timestamp"),
            "upload_date": info.get("upload_date"),
            "duration": duration,
            "view_count": int_or_none(view_count),
            "uploader": uploader,
            "cast": performers or None,
            "categories": categories or None,
            "tags": tags or None,
            "age_limit": 18,
            "formats": formats,
            "webpage_url": url,
        }

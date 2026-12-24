"""yt-dlp extractor plugin for porndoe.com.

PornDoe watch pages are server-rendered with schema.org ``VideoObject`` JSON-LD
and HTML tag/category links.  The actual player manifest is loaded by
JavaScript from ``/service/index.json`` (all qualities, including a direct
1080p ``deo`` entry) or from ``/service/embed.json`` (single quality fallback).

The site rejects ordinary HTTP clients with 403, so every request asks yt-dlp
for Chrome impersonation.  When curl_cffi is installed yt-dlp performs the
request with browser TLS/browser fingerprints; if it is unavailable yt-dlp
warns and falls back to its normal HTTP handler.

Install from this folder::

    mkdir -p ~/.config/yt-dlp/plugins/porndoe
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/porndoe/yt_dlp_plugins
"""

from __future__ import annotations

import datetime
import html
import json
import os
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.networking.common import Request
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    unified_timestamp,
    urljoin,
)

__all__ = ["PornDoeIE"]

_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_LOCALES = {"br", "de", "es", "fr", "it"}


def _parse_iso_duration(value):
    """Convert ``T31M51S`` / ``PT31M51S`` to seconds."""
    match = re.fullmatch(
        r"P?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?"
        r"(?:(\d+(?:\.\d+)?)S)?)?",
        str(value or "").strip(), re.IGNORECASE)
    if not match:
        return None
    days, hours, minutes, seconds = match.groups()
    if not any((days, hours, minutes, seconds)):
        return None
    return int(
        int(days or 0) * 86400 + int(hours or 0) * 3600
        + int(minutes or 0) * 60 + float(seconds or 0))


def _clean_text(value):
    return html.unescape(re.sub(r"<[^>]+>", " ", str(value or ""))).strip()


def _normalize(value):
    return " ".join(
        re.sub(r"[\W_]+", " ", str(value or "").casefold()).split())


def _absolute_url(value, base="https://porndoe.com/"):
    value = html.unescape(str(value or "")).strip()
    if not value:
        return None
    if value.startswith("//"):
        value = "https:" + value
    return urljoin(base, value)


def _split_list(values):
    names = []
    seen = set()
    for value in values or []:
        name = _clean_text(value).rstrip(",").strip()
        key = name.casefold()
        if name and key not in seen:
            seen.add(key)
            names.append(name)
    return names


def _tag_links(webpage):
    categories, tags = [], []
    pattern = re.compile(
        r'<a class="-pc-item" href="(/(?:category|tag)/[^"]+)"'
        r'\s+title="([^"]*)"', re.IGNORECASE)
    for match in pattern.finditer(webpage):
        name = _clean_text(match.group(2))
        if not name:
            continue
        if "/category/" in match.group(1):
            categories.append(name)
        else:
            tags.append(name)
    return _split_list(categories), _split_list(tags)


class PornDoeIE(InfoExtractor):
    _VALID_URL = r"""(?x)
        https?://(?:www\.)?
        (?:(?P<lang>[a-z]{2})\.)?porndoe\.com/
        (?:(?P<pathlang>[a-z]{2})/)?
        (?:
            watch/(?P<id>[a-z0-9]+)/?
            |
            embed/(?P<embed_id>[a-z0-9]+)/?
        )
    """
    _TESTS = [{
        "url": "https://porndoe.com/watch/pd0e9i5x1l3x",
        "info_dict": {
            "id": "pd0e9i5x1l3x",
            "ext": "mp4",
            "title": (
                "Curvy Trans Beauty Strokes His Cock While Kissing Him Deep"),
            "duration": 84,
            "upload_date": "20261201",
            "age_limit": 18,
            "thumbnail": r"re:^https?://p\.cdnc\.porndoe\.com/",
            "uploader": "Black TGirls",
        },
        "params": {"skip_download": True},
    }, {
        "url": "https://br.porndoe.com/watch/pd0e9i5x1l3x",
        "only_matching": True,
    }, {
        "url": "https://porndoe.com/embed/pd0e9i5x1l3x",
        "only_matching": True,
    }]

    # -- metadata helpers -------------------------------------------------

    @staticmethod
    def _json_ld_video(webpage, video_id):
        for match in re.finditer(
                r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>'
                r'(.*?)</script>', webpage, re.S | re.I):
            try:
                data = json.loads(match.group(1).strip())
            except (TypeError, ValueError):
                continue
            stack = [data]
            while stack:
                item = stack.pop()
                if isinstance(item, list):
                    stack.extend(item)
                    continue
                if not isinstance(item, dict):
                    continue
                if item.get("@type") == "VideoObject":
                    return item
                graph = item.get("@graph")
                if isinstance(graph, list):
                    stack.extend(graph)
        return None

    @staticmethod
    def _service_matches(payload, video_id):
        if not isinstance(payload, dict):
            return False
        player = payload.get("player")
        if not isinstance(player, dict):
            return False
        link = str(player.get("link") or "")
        return not link or video_id.casefold() in link.casefold()

    def _request_target(self, url):
        """Return a yt-dlp request target with PornDoe's proxy policy.

        PornDoe's edge rejects the shared datacenter proxy with HTTP 403.
        Mirror the Stash scraper: use direct egress by default, honour an
        explicit ``PORNDOE_PROXY`` (``direct``/``none``/``off`` forces direct),
        and keep the configured yt-dlp proxy only when
        ``PORNDOE_USE_GLOBAL_PROXY`` is enabled.  Without a configured proxy,
        a plain URL keeps tests and direct commands unchanged.
        """
        specific = os.environ.get("PORNDOE_PROXY")
        if specific is not None:
            value = specific.strip()
            if not value or value.casefold() in ("direct", "none", "off"):
                return Request(url, proxies={"all": None})
            return Request(url, proxies={"all": value})
        if os.environ.get("PORNDOE_USE_GLOBAL_PROXY", "").strip().casefold() in (
                "1", "true", "yes", "on"):
            return url
        if self.get_param("proxy"):
            return Request(url, proxies={"all": None})
        return url

    def _download_json_optional(self, url, video_id, **kwargs):
        data = self._download_json(
            self._request_target(url), video_id, fatal=False,
            impersonate="chrome", **kwargs)
        return data if isinstance(data, dict) else None

    # -- formats ----------------------------------------------------------

    def _build_format(self, item, kind, page_url, seen_urls, seen_ids):
        if not isinstance(item, dict) or item.get("type") != "video":
            return None
        url = _absolute_url(item.get("link"), page_url)
        if not url or not url.startswith("http") or url in seen_urls:
            return None
        seen_urls.add(url)

        height = int_or_none(item.get("height"))
        width = int_or_none(item.get("width"))
        name = _clean_text(item.get("name"))
        if kind == "hls":
            prefix = "hls"
            ext = "mp4"
            protocol = "m3u8_native"
        else:
            prefix = "http"
            ext = determine_ext(urllib.parse.urlsplit(url).path) or "mp4"
            protocol = "https"
        format_id = f"{prefix}-{height}p" if height else prefix
        suffix = 2
        base_id = format_id
        while format_id in seen_ids:
            format_id = f"{base_id}-{suffix}"
            suffix += 1
        seen_ids.add(format_id)

        fmt = {
            "url": url,
            "format_id": format_id,
            "format_note": name or None,
            "ext": ext,
            "protocol": protocol,
            "http_headers": {
                "Referer": page_url,
                "User-Agent": _USER_AGENT,
            },
        }
        if height:
            fmt["height"] = height
            fmt["preference"] = height
        if width:
            fmt["width"] = width
        tbr = int_or_none(item.get("bitrate"))
        if tbr:
            fmt["tbr"] = tbr
        return fmt

    def _formats_from_service(self, payload, page_url):
        seen_urls = set()
        seen_ids = set()
        formats = []
        if not isinstance(payload, dict):
            return formats
        player = payload.get("player")
        if not isinstance(player, dict):
            return formats
        sources = player.get("sources")
        if not isinstance(sources, dict):
            return formats
        for kind in ("hls", "mp4", "deo"):
            for item in sources.get(kind) or []:
                fmt = self._build_format(
                    item, kind, page_url, seen_urls, seen_ids)
                if fmt:
                    formats.append(fmt)
        return formats

    def _formats_from_embed(self, payload, page_url):
        seen_urls = set()
        seen_ids = set()
        formats = []
        if not isinstance(payload, dict):
            return formats
        video = payload.get("video")
        if not isinstance(video, dict):
            return formats
        sources = video.get("source")
        if not isinstance(sources, dict):
            return formats
        for kind in ("hls", "mp4"):
            fmt = self._build_format(
                sources.get(kind), kind, page_url, seen_urls, seen_ids)
            if fmt:
                formats.append(fmt)
        return formats

    # -- extraction -------------------------------------------------------

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group("id") or mobj.group("embed_id")
        video_id = video_id.casefold()

        locale = mobj.group("pathlang") or mobj.group("lang")
        if locale and locale not in _LOCALES:
            locale = None
        host = f"{locale}.porndoe.com" if locale else "porndoe.com"
        page_url = f"https://{host}/watch/{video_id}"

        webpage = self._download_webpage(
            self._request_target(page_url), video_id,
            note="Downloading video page",
            headers={"Referer": f"https://{host}/"},
            impersonate="chrome")

        video_ld = self._json_ld_video(webpage, video_id) or {}

        service_data = self._download_json_optional(
            f"https://{host}/service/index.json", video_id,
            note="Downloading player manifest",
            headers={
                "Referer": page_url,
                "X-Requested-With": "XMLHttpRequest",
            })
        service = (service_data or {}).get("payload")
        if not self._service_matches(service, video_id):
            service = None

        formats = self._formats_from_service(service, page_url)
        if not formats:
            embed_data = self._download_json_optional(
                f"https://{host}/service/embed.json", video_id,
                note="Downloading embed manifest",
                headers={
                    "Referer": f"https://{host}/embed/{video_id}",
                    "X-Requested-With": "XMLHttpRequest",
                })
            embed = (embed_data or {}).get("payload")
            formats = self._formats_from_embed(embed, page_url)
        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True)

        title = _clean_text(video_ld.get("name"))
        if not title:
            title = self._og_search_title(webpage, default=None)
        if not title:
            title = self._html_extract_title(webpage, default=None)
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)
        title = re.sub(
            r"(?i)\s+on\s+PornDoe(?:\.com)?\s*$", "", title).strip()

        description = _clean_text(video_ld.get("description"))
        if _normalize(description) == _normalize(title):
            description = None

        thumbnails = video_ld.get("thumbnailUrl") or []
        if isinstance(thumbnails, str):
            thumbnails = [thumbnails]
        thumbnail = None
        if isinstance(service, dict):
            player = service.get("player")
            if isinstance(player, dict):
                thumbnail = _absolute_url(player.get("poster"), page_url)
        if not thumbnail:
            thumbnail = next(
                (_absolute_url(item, page_url) for item in thumbnails if item),
                None)
        if not thumbnail:
            thumbnail = self._og_search_thumbnail(webpage, default=None)

        timestamp = unified_timestamp(video_ld.get("uploadDate"))
        upload_date = None
        if timestamp is not None:
            upload_date = datetime.datetime.fromtimestamp(
                timestamp, datetime.timezone.utc).strftime("%Y%m%d")

        studio = None
        uploader = uploader_url = None
        for key in ("producer", "publisher"):
            value = video_ld.get(key)
            if isinstance(value, list):
                value = value[0] if value else None
            if isinstance(value, dict) and _clean_text(value.get("name")):
                studio = value
                break
        if studio:
            uploader = _clean_text(studio.get("name"))
            uploader_url = _absolute_url(studio.get("url"), page_url)

        cast = []
        actor = video_ld.get("actor") or []
        if isinstance(actor, dict):
            actor = [actor]
        for person in actor:
            if isinstance(person, dict):
                name = _clean_text(person.get("name"))
                if name:
                    cast.append(name)

        categories, tags = _tag_links(webpage)

        statistics = video_ld.get("interactionStatistic") or {}
        view_count = None
        if isinstance(statistics, dict):
            view_count = int_or_none(
                statistics.get("userInteractionCount"))
        elif isinstance(statistics, list):
            for item in statistics:
                if isinstance(item, dict):
                    view_count = int_or_none(
                        item.get("userInteractionCount"))
                    if view_count is not None:
                        break

        canonical = self._html_search_regex(
            r'<link[^>]+rel=["\']canonical["\'][^>]+'
            r'href=["\']([^"\']+)["\']',
            webpage, "canonical URL", default=None)
        webpage_url = _absolute_url(
            canonical or video_ld.get("contentUrl"), page_url) or page_url

        info = {
            "id": video_id,
            "display_id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": webpage_url,
            "thumbnail": thumbnail,
            "description": description,
            "duration": _parse_iso_duration(video_ld.get("duration")),
            "upload_date": upload_date,
            "timestamp": timestamp,
            "view_count": view_count,
            "cast": cast or None,
            "categories": categories or None,
            "tags": tags or None,
        }
        if uploader:
            info["uploader"] = uploader
        if uploader_url:
            info["uploader_url"] = uploader_url
        return info

"""yt-dlp extractor plugin for pornflip.com.

PornFlip serves a server-rendered video page with:

* a JSON-LD ``VideoObject`` block (title, upload date, ISO-8601 duration,
  thumbnail, view count);
* an HTML5 ``<video>`` element whose source is an HLS "URLset" master
  playlist (``.../.urlset/master.m3u8``); and
* a details block with pornstars, categories, tags and related channels.

Older pages used a DASH manifest (``.../dash/<id>/manifest.mpd``).  The
extractor supports the current HLS source as well as DASH and direct MP4/WebM
sources, and always reports the canonical slugged page as ``webpage_url``.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/pornflip
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/pornflip/yt_dlp_plugins
"""

from __future__ import annotations

import datetime
import html
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    clean_html,
    determine_ext,
    int_or_none,
    parse_duration,
    parse_iso8601,
    urljoin,
)

__all__ = ["PornFlipIE"]

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

_MEDIA_TAG_RE = re.compile(r"<(?:video|source)\b[^>]*>", re.I | re.S)

# PornFlip descriptions are occasionally double-encoded.
_MOJIBAKE = {
    "\u00e2\u20ac\u2122": "\u2019",
    "\u00e2\u20ac\u02dc": "\u2018",
    "\u00e2\u20ac\u0153": "\u201c",
    "\u00e2\u20ac\u009d": "\u201d",
    "\u00e2\u20ac\u201d": "\u2014",
    "\u00e2\u20ac\u201c": "\u2013",
    "\u00c2\u00a0": " ",
}


def _fix_mojibake(value):
    for bad, good in _MOJIBAKE.items():
        value = value.replace(bad, good)
    return value


def _attr(tag, name):
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag, re.I | re.S)
    return html.unescape(match.group(2)).strip() if match else None


def _unique(values):
    seen = set()
    result = []
    for value in values:
        value = (value or "").strip()
        if not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


class PornFlipIE(InfoExtractor):
    _VALID_URL = r"""(?x)
        https?://(?:www\.)?pornflip\.com/
        (?:
            (?:v|sv|embed)/(?P<embed_id>[A-Za-z0-9_-]{11})
            |
            (?P<id>[A-Za-z0-9_-]{11})(?:/pc)?/(?P<display_id>[^/?#]+)
        )
    """

    _TESTS = [
        {
            "url": (
                "https://www.pornflip.com/47Z1KrGKJmS/"
                "two-young-damsels-smooching-and-sharing-his-large-dick"
            ),
            "info_dict": {
                "id": "47Z1KrGKJmS",
                "ext": "mp4",
                "title": (
                    "Two young damsels smooching and sharing his large dick"
                ),
                "duration": 580,
                "upload_date": "20261201",
                "uploader": "tiffany2002hn",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": (
                "https://www.pornflip.com/MsxN9dglcSs/pc/"
                "brazzers-she-likes-a-big-load-with-lucy-foxx-money-birdette-"
                "ethan-seeks"
            ),
            "info_dict": {
                "id": "MsxN9dglcSs",
                "ext": "mp4",
                "title": (
                    "Brazzers - She Likes A Big Load With Lucy Foxx, "
                    "Money Birdette, Ethan Seeks"
                ),
                "duration": 456,
                "upload_date": "20250325",
                "uploader": "Brazzers",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://www.pornflip.com/v/47Z1KrGKJmS",
            "only_matching": True,
        },
        {
            "url": "https://www.pornflip.com/sv/47Z1KrGKJmS",
            "only_matching": True,
        },
        {
            "url": "https://www.pornflip.com/embed/47Z1KrGKJmS",
            "only_matching": True,
        },
    ]

    def _download_page(self, video_id):
        return self._download_webpage(
            f"https://www.pornflip.com/v/{video_id}",
            video_id,
            note="Downloading video page",
            headers=_HEADERS,
        )

    def _find_media_urls(self, webpage):
        """Return (hls, dash, direct) URL lists found on the page."""
        page = webpage.replace("\\/", "/")
        hls = []
        dash = []
        direct = []

        # Prefer the actual <video>/<source> element.
        for tag in _MEDIA_TAG_RE.findall(page):
            src = _attr(tag, "src")
            if not src:
                continue
            src = src.strip()
            if not src:
                continue
            if ".m3u8" in src.casefold():
                hls.append(src)
            elif ".mpd" in src.casefold():
                dash.append(src)
            elif determine_ext(src) in ("mp4", "webm", "mkv"):
                direct.append(src)

        if not hls:
            hls.extend(
                match.group(0)
                for match in re.finditer(
                    r"(?:https?:)?//[^\"'\s<>]+?\.m3u8(?:\?[^\"'\s<>]*)?",
                    page,
                    re.I,
                )
            )
        if not dash:
            dash.extend(
                match.group(0)
                for match in re.finditer(
                    r"(?:https?:)?//[^\"'\s<>]+?\.mpd(?:\?[^\"'\s<>]*)?",
                    page,
                    re.I,
                )
            )
        if not hls and not dash and not direct:
            # Only scan loose MP4 URLs as a last resort; the HLS URLset
            # contains comma-separated ".mp4" fragments that are not files.
            for match in re.finditer(
                    r"(?:https?:)?//[^\"'\s<>]+?\.(?:mp4|webm)"
                    r"(?:\?[^\"'\s<>]*)?",
                    page,
                    re.I,
            ):
                url = match.group(0)
                if "," in url or ".urlset" in url.casefold():
                    continue
                direct.append(url)

        return _unique(hls), _unique(dash), _unique(direct)

    def _extract_formats(self, webpage, video_id, page_url):
        hls_urls, dash_urls, direct_urls = self._find_media_urls(webpage)
        headers = dict(_HEADERS, Referer=page_url)
        formats = []

        for hls_url in hls_urls:
            formats.extend(self._extract_m3u8_formats(
                hls_url,
                video_id,
                "mp4",
                entry_protocol="m3u8_native",
                m3u8_id="hls",
                headers=headers,
                fatal=False,
            ))

        for dash_url in dash_urls:
            formats.extend(self._extract_mpd_formats(
                dash_url,
                video_id,
                mpd_id="dash",
                headers=headers,
                fatal=False,
            ))

        for index, direct_url in enumerate(direct_urls):
            ext = determine_ext(direct_url) or "mp4"
            formats.append({
                "url": direct_url,
                "format_id": f"http-{index}" if index else "http",
                "ext": ext,
                "http_headers": headers,
            })

        # If manifest parsing failed (for example a temporary CDN error),
        # still hand the manifest to yt-dlp so a later download can retry it.
        if not formats and hls_urls:
            formats.append({
                "url": hls_urls[0],
                "format_id": "hls",
                "ext": "mp4",
                "protocol": "m3u8_native",
                "http_headers": headers,
            })
        if not formats and dash_urls:
            formats.append({
                "url": dash_urls[0],
                "format_id": "dash",
                "ext": "mp4",
                "protocol": "http_dash_segments",
                "http_headers": headers,
            })

        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True)
        return formats

    def _detail_list(self, webpage, label):
        """Return the anchor names from the detail block item *label*."""
        block = self._search_regex(
            rf"<li[^>]*>\s*<span>\s*(?:<span>)?\s*{re.escape(label)}\s*:"
            rf"</span>(.*?)</li>",
            webpage,
            f"{label} list",
            default="",
            flags=re.I | re.S,
        )
        names = []
        for match in re.finditer(r"<a\b[^>]*>(.*?)</a>", block, re.S | re.I):
            name = clean_html(match.group(1))
            if name:
                names.append(name.strip())
        return _unique(names)

    def _related_channel(self, webpage, page_url):
        block = self._search_regex(
            r"<li[^>]*>\s*<span>\s*(?:<span>)?\s*Related Channels?\s*:"
            r"</span>(.*?)</li>",
            webpage,
            "related channel",
            default="",
            flags=re.I | re.S,
        )
        match = re.search(
            r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', block, re.S | re.I)
        if not match:
            return None, None
        name = clean_html(match.group(2))
        url = urljoin(page_url, html.unescape(match.group(1)))
        return (name.strip() or None), url

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group("id") or mobj.group("embed_id")
        if not video_id:
            raise ExtractorError("Unable to extract video id", expected=True)

        webpage = self._download_page(video_id)

        title = self._html_search_regex(
            r"<h1[^>]*>(.*?)</h1>",
            webpage,
            "title",
            default=None,
            flags=re.S,
        )
        if not title:
            title = (
                self._og_search_title(webpage, default=None)
                or self._html_extract_title(webpage, default=None)
            )
        if not title:
            raise ExtractorError(
                "Unable to extract video title", expected=True)
        title = title.strip()

        default_canonical = (
            url if mobj.group("display_id")
            else f"https://www.pornflip.com/v/{video_id}"
        )
        canonical_url = self._og_search_url(webpage, default=None)
        if not canonical_url:
            canonical_url = self._search_regex(
                r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)',
                webpage,
                "canonical URL",
                default=default_canonical,
            )
        canonical_url = urljoin("https://www.pornflip.com/", canonical_url)

        description = self._html_search_regex(
            r'<div[^>]*class="[^"]*detail-block[^"]*"[^>]*>.*?'
            r"<p[^>]*>(.*?)</p>",
            webpage,
            "description",
            default=None,
            flags=re.S,
        )
        if description:
            description = _fix_mojibake(description.strip())
        if not description:
            description = self._og_search_description(webpage, default=None)
            if description:
                description = re.sub(
                    r"\s*\(\d+\s*min\)\s*Stream on PornFlip.*$",
                    "",
                    description,
                    flags=re.I,
                ).strip() or None
                if description:
                    description = _fix_mojibake(description)

        duration = parse_duration(self._search_regex(
            r'"duration"\s*:\s*"([^"]+)"',
            webpage,
            "duration",
            default=None,
        ))
        if not duration:
            duration = parse_duration(self._og_search_property(
                "video:duration", webpage, default=None))

        upload_date_value = self._search_regex(
            r'"uploadDate"\s*:\s*"([^"]+)"',
            webpage,
            "upload date",
            default=None,
        )
        timestamp = parse_iso8601(upload_date_value) if upload_date_value else None
        upload_date = None
        if timestamp is not None:
            upload_date = datetime.datetime.fromtimestamp(
                timestamp, datetime.timezone.utc).strftime("%Y%m%d")

        thumbnail = (
            self._og_search_thumbnail(webpage, default=None)
            or self._search_regex(
                r'"thumbnailUrl"\s*:\s*\[\s*"([^"]+)"',
                webpage,
                "thumbnail",
                default=None,
            )
        )
        if thumbnail:
            thumbnail = urljoin(canonical_url, html.unescape(thumbnail))

        view_count = int_or_none(self._search_regex(
            r'"interactionCount"\s*:\s*"([^"]+)"',
            webpage,
            "view count",
            default=None,
        ))

        uploader = self._html_search_regex(
            r'<h2[^>]*class="[^"]*title-chanel[^"]*"[^>]*>.*?'
            r"<a\b[^>]*>(.*?)</a>",
            webpage,
            "uploader",
            default=None,
            flags=re.S,
        )
        uploader_url = self._search_regex(
            r'<h2[^>]*class="[^"]*title-chanel[^"]*"[^>]*>.*?'
            r'<a\b[^>]*href="([^"]+)"',
            webpage,
            "uploader URL",
            default=None,
            flags=re.S,
        )
        uploader = uploader.strip() if uploader else None
        uploader_url = (
            urljoin(canonical_url, html.unescape(uploader_url))
            if uploader_url else None
        )

        channel_name, channel_url = self._related_channel(
            webpage, canonical_url)
        if channel_name:
            uploader = channel_name
            uploader_url = channel_url

        uploader_id = None
        if uploader_url:
            path = urljoin("https://www.pornflip.com/", uploader_url)
            uploader_id = path.rstrip("/").rsplit("/", 1)[-1] or None

        cast = self._detail_list(webpage, "Pornstars")
        categories = self._detail_list(webpage, "Categories")
        tags = _unique(categories + self._detail_list(webpage, "Tags"))

        formats = self._extract_formats(webpage, video_id, canonical_url)

        info = {
            "id": video_id,
            "display_id": mobj.group("display_id"),
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": canonical_url,
            "thumbnail": thumbnail,
            "description": description,
            "duration": duration,
            "timestamp": timestamp,
            "upload_date": upload_date,
            "uploader": uploader,
            "uploader_id": uploader_id,
            "uploader_url": uploader_url,
            "channel": uploader,
            "channel_url": uploader_url,
            "view_count": view_count,
            "cast": cast,
            "categories": categories,
            "tags": tags,
        }
        return {key: value for key, value in info.items()
                if value not in (None, "", [], {})}

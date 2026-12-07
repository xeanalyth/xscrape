"""yt-dlp extractor for iceporn.com and iceporn.tv.

The site used to expose ``/player_config_json/`` with MP4 files.  Current
pages embed a JWPlayer setup instead: a primary HLS source plus a fallback
list of HLS/MP4/WebM files.  Watch URLs may be numeric
(``/video/<id>/<slug>``) or slug-only (``/video/<slug>``), so the numeric id
is read from the page when the URL does not contain one.

There is no bundled IcePorn extractor, so this plugin is the only IE for the
site.
"""

from __future__ import annotations

import datetime
import html
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    parse_duration,
    str_or_none,
    url_or_none,
    urljoin,
)

__all__ = ["IcePornIE"]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_JSON_ACCEPT = "application/json, text/javascript, */*; q=0.01"
_QUALITY_HEIGHTS = {"lq": 320, "hq": 720, "4k": 2160}


def _today():
    return datetime.datetime.now(datetime.timezone.utc).date()


def _clean_text(value):
    text = re.sub(r"(?is)<br\s*/?>", "\n", value or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+([,.;:!?])", r"\1", html.unescape(text))
    return " ".join(text.split())


def _attr(tag, name):
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag or "",
        re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _anchors(block):
    for match in re.finditer(r"<a\b([^>]*)>(.*?)</a>", block or "", re.S | re.I):
        attrs = match.group(1)
        href = _attr(attrs, "href") or ""
        if href:
            yield href, _clean_text(match.group(2)), attrs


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


def _bottom_block(webpage):
    match = re.search(
        r'<div[^>]+class="[^"]*\bbottom\b[^"]*"[^>]*>(.*?)'
        r'(?=<div[^>]+class="[^"]*\bbox_report\b|$)', webpage, re.S | re.I)
    return match.group(1) if match else webpage


def _clean_title(value):
    text = _clean_text(value)
    text = re.sub(
        r"(?i)\s+-\s+(?:porn\s+tube|sex\s+videos|free\s+porn).*$", "", text)
    text = re.sub(r"(?i)\s*-\s*iceporn(?:\.(?:com|club|net|tv))?.*$", "", text)
    return text.strip()


def _relative_date(value):
    text = _clean_text(value)
    if not text:
        return None
    today = _today()
    lowered = text.casefold()
    if "today" in lowered:
        return today
    if "yesterday" in lowered:
        return today - datetime.timedelta(days=1)
    dotted = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$", text)
    if dotted:
        day, month, year = (int(part) for part in dotted.groups())
        try:
            return datetime.date(year, month, day)
        except ValueError:
            return None
    match = re.search(
        r"(?i)\b(\d+)\s*(minute|minutes|hour|hours|day|days|week|weeks|"
        r"month|months|year|years)\b", text)
    if not match:
        return None
    amount = int(match.group(1))
    unit = match.group(2).casefold().rstrip("s")
    if unit in ("minute", "hour"):
        days = 0
    elif unit == "week":
        days = amount * 7
    elif unit == "month":
        days = amount * 30
    elif unit == "year":
        days = amount * 365
    else:
        days = amount
    return today - datetime.timedelta(days=days)


def _js_literal_after(webpage, marker, open_char, close_char):
    """Return the balanced JS object/array literal following *marker*."""
    marker_pos = webpage.find(marker)
    if marker_pos < 0:
        return None
    start = webpage.find(open_char, marker_pos + len(marker))
    if start < 0:
        return None
    depth = 0
    quote = None
    escaped = False
    for index in range(start, len(webpage)):
        char = webpage[index]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in "\"'":
            quote = char
        elif char == open_char:
            depth += 1
        elif char == close_char:
            depth -= 1
            if depth == 0:
                return webpage[start:index + 1]
    return None


def _categories_block(webpage):
    match = re.search(
        r'<div[^>]+class="[^"]*\bdata_categories\b[^"]*"[^>]*>(.*?)</div>\s*</div>',
        webpage, re.S | re.I)
    return match.group(1) if match else ""


def _scene_links(webpage):
    """Return (performers, channel, uploader, category_names, tag_names)."""
    bottom = _bottom_block(webpage)
    performers = []
    channel = uploader = None
    categories = []

    for href, text, attrs in _anchors(bottom):
        absolute = urljoin("https://www.iceporn.com/", href)
        if not absolute:
            continue
        classes = (_attr(attrs, "class") or "").casefold()
        if "/pornstar/" in href and text:
            performers.append({"name": text, "url": absolute})
        elif "/channel/" in href and text:
            name = re.sub(r"(?i)^\s*submitted\s*:\s*", "", text).strip()
            if name:
                channel = {"name": name, "url": absolute}
        elif "/user/" in href and text and "video-pornstars" not in classes:
            name = re.sub(r"(?i)^\s*submitted\s*:\s*", "", text).strip()
            if name:
                uploader = {"name": name, "url": absolute}

    for href, text, attrs in _anchors(_categories_block(webpage)):
        absolute = urljoin("https://www.iceporn.com/", href)
        if not absolute:
            continue
        classes = (_attr(attrs, "class") or "").casefold()
        if "/pornstar/" in href or "video-pornstars" in classes:
            if text:
                performers.append({"name": text, "url": absolute})
            continue
        if "/partner/" in href or not text:
            continue
        categories.append(text)

    if not categories:
        # Current pages list categories as /category/ links in QuickLinks.
        for href, text, _attrs in _anchors(bottom):
            if "/category/" in href and text:
                categories.append(text)

    return performers, channel, uploader, _dedupe(categories)


class IcePornIE(InfoExtractor):
    _VALID_URL = r"""(?x)
        https?://(?:(?:www|m)\.)?iceporn\.(?:com|club|net|tv)/
        (?:video/(?:(?P<id>\d+)(?:/(?P<display_id>[^/?#]+))?
                   |(?P<slug>[^/?#]+))
         | embed/(?P<embed_id>\d+))
    """
    _TESTS = [{
        "url": (
            "https://www.iceporn.com/video/7736566/"
            "abella-danger-returns-to-suck-fuck-and-deliver-a-joi"),
        "info_dict": {
            "id": "7736566",
            "ext": "mp4",
            "title": "Abella Danger Returns To Suck Fuck And Deliver A JOI",
            "duration": 603,
            "upload_date": r"re:\d{8}",
            "age_limit": 18,
            "uploader": "Mr Pov",
            "channel": "Mr Pov",
            "cast": ["Abella Danger"],
            "categories": ["Amateur", "Big Boobs", "Blowjob", "Brunette",
                           "Casting", "Doggystyle", "Facial", "Handjob",
                           "Hardcore", "Hd", "POV", "Small tits"],
        },
        "params": {"skip_download": True},
    }, {
        "url": "https://www.iceporn.com/embed/7736566",
        "only_matching": True,
    }, {
        "url": (
            "https://iceporn.tv/video/"
            "surprise-anal-threesome-with-my-gf-and-her-french-friend"),
        "only_matching": True,
    }]

    def _player_formats(self, player, page_url):
        formats = []
        files = player.get("files")
        if not isinstance(files, dict):
            return formats
        for format_id, format_url in files.items():
            if not format_url:
                continue
            height = _QUALITY_HEIGHTS.get(str(format_id).casefold())
            fmt = {
                "url": format_url,
                "format_id": str(format_id),
                "ext": determine_ext(format_url, "mp4"),
                "http_headers": {
                    "Referer": page_url,
                    "User-Agent": _USER_AGENT,
                },
            }
            if height:
                fmt["height"] = height
                fmt["format_note"] = f"{height}p"
            formats.append(fmt)
        return formats

    def _source_formats(self, source, video_id, page_url):
        if not isinstance(source, dict):
            return []
        source_url = url_or_none(str(source.get("file") or "").replace("\\/", "/"))
        if not source_url:
            return []
        headers = {"Referer": page_url, "User-Agent": _USER_AGENT}
        ext = determine_ext(source_url)
        if ext == "m3u8":
            return self._extract_m3u8_formats(
                source_url, video_id, "mp4", m3u8_id="hls", fatal=False,
                headers=headers)
        if ext == "mpd":
            return self._extract_mpd_formats(
                source_url, video_id, mpd_id="dash", fatal=False,
                headers=headers)
        height = int_or_none(source.get("height"))
        label = str_or_none(source.get("label"))
        fmt = {
            "url": source_url,
            "ext": ext or "mp4",
            "http_headers": headers,
        }
        if height:
            fmt["height"] = height
        if label:
            fmt["format_id"] = label.casefold().replace(" ", "-")
            fmt["format_note"] = label
        return [fmt]

    def _page_formats(self, webpage, video_id, page_url):
        formats = []
        seen = set()
        raw_sources = _js_literal_after(webpage, "const sources", "{", "}")
        if raw_sources:
            sources = self._parse_json(
                raw_sources.replace("\\/", "/"), video_id, fatal=False)
            for fmt in self._source_formats(sources, video_id, page_url):
                if fmt["url"] not in seen:
                    seen.add(fmt["url"])
                    formats.append(fmt)
        raw_fallback = _js_literal_after(webpage, "playerOpts.sources", "[", "]")
        if raw_fallback:
            sources = self._parse_json(
                raw_fallback.replace("\\/", "/"), video_id, fatal=False)
            if isinstance(sources, list):
                for source in sources:
                    for fmt in self._source_formats(source, video_id, page_url):
                        if fmt["url"] not in seen:
                            seen.add(fmt["url"])
                            formats.append(fmt)
        return formats

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group("id") or mobj.group("embed_id")
        display_id = mobj.group("display_id") or mobj.group("slug")

        page_url = (
            f"https://www.iceporn.com/video/{video_id}"
            if video_id else url)
        webpage = self._download_webpage(
            page_url,
            video_id or display_id or "video",
            note="Downloading video page",
            headers={"User-Agent": _USER_AGENT},
        )

        if not video_id:
            video_id = self._search_regex(
                (r"\bconst\s+id\s*=\s*(\d+)",
                 r"\bconst\s+vid\s*=\s*(\d+)",
                 r"/api/cover/(\d+)/"),
                webpage, "video id")

        player = {}
        try:
            loaded = self._download_json(
                "https://www.iceporn.com/player_config_json/",
                video_id,
                note="Downloading player metadata",
                query={
                    "vid": video_id,
                    "aid": 0,
                    "domain_id": 0,
                    "embed": 0,
                },
                headers={
                    "Accept": _JSON_ACCEPT,
                    "Referer": page_url,
                    "User-Agent": _USER_AGENT,
                },
            )
        except ExtractorError:
            loaded = {}
        if isinstance(loaded, dict):
            player = loaded

        canonical_url = url_or_none(player.get("url")) or url_or_none(
            self._og_search_url(webpage, default=None)) or url
        formats = self._page_formats(webpage, video_id, canonical_url)
        if not formats:
            formats = self._player_formats(player, canonical_url)
        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True)

        title = _clean_title(player.get("title"))
        if not title:
            title = _clean_title(self._og_search_title(webpage, default=None))
        if not title:
            title = _clean_title(self._html_search_regex(
                r'<h1[^>]*class="[^"]*\bVideoTitle\b[^"]*"[^>]*>(.*?)</h1>',
                webpage, "video title", default=None))
        if not title:
            title = _clean_title(self._html_extract_title(webpage, default=None))
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        thumbnail = url_or_none(player.get("poster"))
        if not thumbnail:
            thumbnail = self._og_search_thumbnail(webpage, default=None)

        duration = int_or_none(player.get("duration"))
        if duration is None:
            duration = parse_duration(player.get("duration_format"))
        if duration is None:
            duration = parse_duration(self._html_search_regex(
                (r"Duration\s*:\s*<strong[^>]*>(.*?)</strong>",
                 r'Duration\s*:.*?<span[^>]*class="Value"[^>]*>(.*?)</span>'),
                webpage, "duration", default=None))

        performers, channel, uploader, categories = _scene_links(webpage)
        cast = _dedupe(person["name"] for person in performers)

        upload_date = None
        date_text = self._html_search_regex(
            (r"Added\s+on\s*:\s*<strong[^>]*>(.*?)</strong>",
             r'Publish\s+Date\s*:\s*</span>\s*<span[^>]*class="Value"[^>]*>'
             r"(.*?)</span>"),
            webpage, "upload date", default=None)
        relative = _relative_date(date_text)
        if relative:
            upload_date = relative.strftime("%Y%m%d")

        info = {
            "id": video_id,
            "display_id": display_id or str_or_none(
                str_or_none(canonical_url).rstrip("/").split("/")[-1]
                if canonical_url else None),
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": canonical_url,
            "thumbnail": thumbnail,
            "duration": duration,
            "upload_date": upload_date,
            "categories": categories,
            "tags": categories,
            "cast": cast,
        }
        if channel:
            info["channel"] = channel["name"]
            info["channel_url"] = channel["url"]
            info["uploader"] = channel["name"]
            info["uploader_url"] = channel["url"]
        elif uploader:
            info["uploader"] = uploader["name"]
            info["uploader_url"] = uploader["url"]
        return info

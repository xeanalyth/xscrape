"""yt-dlp extractor plugin for some.porn.

Some.Porn serves a single HLS source (``s.cdn3x.com/get-playlist?...``) from an
HTML5 ``<source>`` tag and puts clean metadata in a schema.org ``VideoObject``
JSON-LD block.  The stock generic extractor finds the HLS URL but leaves the
title with the site suffix and loses the creator/categories.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/someporn
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/someporn/yt_dlp_plugins
"""

from __future__ import annotations

import datetime
import html
import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    parse_duration,
    parse_iso8601,
    urljoin,
)

__all__ = ["SomePornIE"]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

_SOURCE_RE = re.compile(r"<source\b(?P<attrs>[^>]*)>", re.I)
_ATTR_RE = re.compile(
    r"(?P<key>[^\s=/>]+)\s*=\s*(?P<quote>[\"'])(?P<value>.*?)(?P=quote)",
    re.S,
)

# The some.porn media CDN intermittently answers the playlist endpoint with
# 403/404/429/5xx or a read timeout, even for playable videos.  Retry a small,
# bounded number of times before surfacing the failure.
_HLS_RETRY_ATTEMPTS = 3
_HLS_RETRY_DELAYS = (5, 15)
_HLS_RETRYABLE_STATUS = {403, 404, 408, 425, 429}
_HLS_RETRY_RE = re.compile(
    r"(?i)(?:"
    r"http\s+error\s+(?:403|404|408|425|429|5\d\d)\b|"
    r"timed?\s*out|timeout|"
    r"connection\s+(?:reset|refused|aborted|error)|"
    r"temporary\s+failure|transport\s+error|remote\s+end\s+closed|"
    r"incompleteread|bad\s+gateway|gateway\s+time-?out|"
    r"service\s+unavailable"
    r")"
)


def _is_retryable_hls_error(err):
    cause = getattr(err, "cause", None)
    status = getattr(cause, "status", None)
    if isinstance(status, int):
        return status in _HLS_RETRYABLE_STATUS or 500 <= status <= 599
    return bool(_HLS_RETRY_RE.search(f"{err} {cause or ''}"))


def _attrs(tag):
    return {
        match.group("key").lower(): html.unescape(match.group("value"))
        for match in _ATTR_RE.finditer(tag)
    }


def _absolute_url(value, base):
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urljoin(base, text)


def _clean_title(value):
    title = html.unescape(re.sub(r"<[^>]+>", "", str(value or ""))).strip()
    title = re.sub(
        r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$", "", title)
    title = re.sub(
        r"(?i)^\s*some\s*[.\-]?\s*porn\s*[-\u2013|]\s*"
        r"|\s*[-\u2013|]\s*some\s*[.\-]?\s*porn(?:\.com)?\s*$",
        "", title,
    )
    return " ".join(title.split())


def _json_ld(webpage, wanted):
    found = []
    for match in re.finditer(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>'
        r"(.*?)</script>",
        webpage,
        re.S | re.I,
    ):
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            continue
        candidates = data if isinstance(data, list) else [data]
        for item in candidates:
            if isinstance(item, dict) and item.get("@type") == wanted:
                found.append(item)
    return found


def _clean_text(value):
    return " ".join(
        html.unescape(re.sub(r"<[^>]+>", " ", str(value or ""))).split())


def _categories(webpage):
    names = []
    for match in re.finditer(
        r'<a\b[^>]*\bhref=["\'](?:(?:/gay|/shemale))?/c/\d+/[^"\']*["\']'
        r"[^>]*>(.*?)</a>",
        webpage,
        re.S | re.I,
    ):
        name = _clean_text(match.group(1))
        if name:
            names.append(name)
    return list(dict.fromkeys(names))


def _cast(webpage):
    names = []
    for match in re.finditer(
        r'<a\b[^>]*\bhref=["\'](?:(?:/gay|/shemale))?/pornmodels/'
        r'[^"\']+["\'][^>]*>(.*?)</a>',
        webpage,
        re.S | re.I,
    ):
        name = _clean_text(match.group(1))
        if name:
            names.append(name)
    return list(dict.fromkeys(names))


def _height(value):
    match = re.search(r"(?<!\d)(\d{3,4})\s*p\b", str(value or ""), re.I)
    if match:
        return int(match.group(1))
    match = re.fullmatch(r"\s*(\d{3,4})\s*", str(value or ""))
    return int(match.group(1)) if match else None


def _upload_date(value):
    timestamp = parse_iso8601(str(value or ""))
    if timestamp is not None:
        return datetime.datetime.fromtimestamp(
            timestamp, datetime.timezone.utc).strftime("%Y%m%d")
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(value or ""))
    return "".join(match.groups()) if match else None


class SomePornIE(InfoExtractor):
    _VALID_URL = r"""(?x)
        https?://(?:www\.)?some\.porn/
        (?:(?:gay|shemale)/)?
        (?:video|embed)/
        (?P<id>\d+)
        (?:/(?P<display_id>[^/?#]+))?
    """

    _TESTS = [
        {
            "url": (
                "https://some.porn/video/329328/"
                "damn-stepdad-you-have-a-massive-cock"
            ),
            "info_dict": {
                "id": "329328",
                "display_id": "damn-stepdad-you-have-a-massive-cock",
                "ext": "mp4",
                "title": "Damn, stepdad you have a MASSIVE cock!",
                "upload_date": "20261201",
                "duration": 480,
                "age_limit": 18,
                "uploader": "Perved Family",
                "thumbnail": (
                    "https://thumbs.some.porn/mP/g1/u_/RO/R/screens/000.jpg"
                ),
                "categories": [
                    "cumshot", "old-young 18+", "Reality", "blowjob",
                    "facial", "bald pussy", "big dick", "doggystyle",
                    "family", "stepdaughter", "stepdad", "parody",
                ],
            },
            "params": {"skip_download": True},
        },
        {
            "url": (
                "https://some.porn/embed/329328/"
                "damn-stepdad-you-have-a-massive-cock"
            ),
            "only_matching": True,
        },
        {
            "url": (
                "https://some.porn/gay/video/328136/"
                "let-me-fuck-the-ceos-twink-stepson"
            ),
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group("id")
        display_id = mobj.group("display_id") or video_id
        page_url = (
            f"https://some.porn/video/{video_id}"
            + (f"/{display_id}" if display_id != video_id else "")
        )

        webpage = self._download_webpage(
            page_url,
            video_id,
            note="Downloading video page",
            headers={"User-Agent": _USER_AGENT},
        )

        video = next(iter(_json_ld(webpage, "VideoObject")), {})
        title = _clean_title(video.get("name"))
        if not title:
            title = _clean_title(
                self._og_search_title(webpage, default=None)
                or self._html_extract_title(webpage, default=None))
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        creator = video.get("creator")
        if isinstance(creator, list):
            creator = creator[0] if creator else None
        uploader = uploader_url = uploader_id = None
        if isinstance(creator, dict):
            uploader = _clean_text(creator.get("name")) or None
            uploader_url = _absolute_url(creator.get("url"), page_url)
            if uploader_url:
                uploader_id = uploader_url.rstrip("/").rsplit("/", 1)[-1]

        thumbnail = video.get("thumbnailUrl")
        if isinstance(thumbnail, list):
            thumbnail = next((item for item in thumbnail if item), None)
        thumbnail = _absolute_url(
            thumbnail or self._og_search_thumbnail(webpage, default=None),
            page_url,
        )

        duration = parse_duration(video.get("duration"))
        if duration is None:
            duration = parse_duration(
                self._html_search_meta("video:duration", webpage, default=None))

        upload_date = _upload_date(video.get("uploadDate"))
        if not upload_date:
            upload_date = _upload_date(
                self._html_search_meta(
                    "ya:ovs:upload_date", webpage, default=None))

        formats = self._source_formats(webpage, page_url, video_id)
        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True)

        info = {
            "id": video_id,
            "display_id": display_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": page_url,
            "thumbnail": thumbnail,
            "description": (
                video.get("description")
                or self._og_search_description(webpage, default=None)
            ),
            "duration": duration,
            "upload_date": upload_date,
            "categories": _categories(webpage),
            "cast": _cast(webpage),
        }
        if uploader:
            info["uploader"] = uploader
        if uploader_id:
            info["uploader_id"] = uploader_id
        if uploader_url:
            info["uploader_url"] = uploader_url
        return info

    def _extract_hls_formats(self, source_url, video_id, headers):
        """Fetch the HLS playlist, retrying transient CDN failures."""
        last_error = None
        for attempt in range(1, _HLS_RETRY_ATTEMPTS + 1):
            try:
                self.report_warning("Looking at (%s)", source_url)
                return self._extract_m3u8_formats(
                    source_url,
                    video_id,
                    "mp4",
                    m3u8_id="hls",
                    headers=headers,
                    note="Downloading HLS playlist",
                )
            except ExtractorError as err:
                last_error = err
                if (attempt >= _HLS_RETRY_ATTEMPTS
                        or not _is_retryable_hls_error(err)):
                    raise
                delay = _HLS_RETRY_DELAYS[
                    min(attempt - 1, len(_HLS_RETRY_DELAYS) - 1)]
                self.report_warning(
                    "HLS playlist unavailable (attempt %d/%d), retrying in %ds: %s"
                    % (attempt, _HLS_RETRY_ATTEMPTS, delay, err.orig_msg or err),
                    video_id=video_id,
                )
                self._sleep(delay, video_id)
        raise last_error

    def _source_formats(self, webpage, page_url, video_id):
        formats = []
        seen = set()
        headers = {
            "User-Agent": _USER_AGENT,
            "Referer": page_url,
        }

        for match in _SOURCE_RE.finditer(webpage):
            attrs = _attrs(match.group("attrs"))
            src = attrs.get("src")
            if not src:
                continue
            source_url = _absolute_url(src, page_url)
            if not source_url or source_url in seen:
                continue
            seen.add(source_url)

            media_type = (attrs.get("type") or "").casefold()
            label = (
                attrs.get("title")
                or attrs.get("label")
                or attrs.get("res")
                or attrs.get("data-res")
                or ""
            )
            if (
                "mpegurl" in media_type
                or ".m3u8" in source_url
                or "get-playlist" in source_url
            ):
                formats.extend(self._extract_hls_formats(
                    source_url, video_id, headers))
                continue

            ext = determine_ext(source_url)
            if ext not in ("mp4", "m4v", "webm", "flv"):
                continue
            height = _height(label) or _height(source_url)
            fmt = {
                "url": source_url,
                "ext": ext,
                "http_headers": headers,
            }
            if height:
                fmt["height"] = height
                fmt["format_id"] = f"{height}p"
            else:
                fmt["format_id"] = ext
            formats.append(fmt)

        return formats

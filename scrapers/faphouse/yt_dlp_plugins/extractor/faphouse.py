"""yt-dlp extractor plugin for faphouse.com and fhchannel.com.

FapHouse and FHChannel are the same catalogue on twin domains.  Video pages
use ``/videos/<slug>-<shortid>`` and carry a ``view-state-data`` JSON blob with
the numeric video id, studio, performers, duration and publish date.  The
visible page provides the title, description, poster and categories.

The **full video is purchase-gated**.  The page exposes only a signed free
trailer/preview for many videos (for example ``.../jWz804/trailer/720.mp4``).
This extractor returns that public trailer as the only format and labels it
clearly through ``format_note``.  It never tries to bypass a paywall, DRM or
authentication.  If a page has no public trailer URL, it raises an expected
``ExtractorError`` explaining that the full video requires a purchase.

Install from this folder::

    mkdir -p ~/.config/yt-dlp/plugins/faphouse
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/faphouse/yt_dlp_plugins
"""

from __future__ import annotations

import datetime
import html
import json
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    unified_timestamp,
    urljoin,
)

__all__ = ["FapHouseIE"]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_NO_PUBLIC_MEDIA = (
    "The full video is purchase-gated and the page did not expose a public "
    "trailer/preview URL. FapHouse only publishes a signed free trailer for "
    "some videos; a purchase or subscription is required for the full video. "
    "This extractor does not bypass paywalls, DRM or authentication."
)


def _clean_text(value):
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return " ".join(html.unescape(text).split())


def _normalize(value):
    cleaned = str(value or "").casefold().replace("&", " and ")
    return " ".join(re.sub(r"[\W_]+", " ", cleaned).split())


def _absolute_url(value, base="https://faphouse.com/"):
    value = html.unescape(str(value or "")).strip()
    if not value:
        return None
    if value.startswith("//"):
        value = "https:" + value
    return urljoin(base, value)


def _parse_iso_duration(value):
    """Convert ``1595``, ``26:35``, ``T26M35S`` or ISO-8601 to seconds."""
    text = str(value or "").strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total
    match = re.fullmatch(
        r"P?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?"
        r"(?:(\d+(?:\.\d+)?)S)?)?",
        text, re.IGNORECASE)
    if not match:
        return None
    days, hours, minutes, seconds = match.groups()
    if not any((days, hours, minutes, seconds)):
        return None
    return int(
        int(days or 0) * 86400 + int(hours or 0) * 3600
        + int(minutes or 0) * 60 + float(seconds or 0))


class FapHouseIE(InfoExtractor):
    _VALID_URL = r"""(?x)
        https?://
        (?:(?:www|[a-z]{2})\.)?
        (?:faphouse|fhchannel|fhgte)\.com/
        videos/
        (?:
            (?P<slug>[^/?#]+?)-(?P<shortid>[A-Za-z0-9]{4,12})
            |(?P<shortid_only>[A-Za-z0-9]{4,12})
        )
        /?(?:[?#].*)?$
    """
    _TESTS = [{
        "url": "https://faphouse.com/videos/wrong-cum-stepsister-jWz804",
        "info_dict": {
            "id": "7579434",
            "display_id": "jWz804",
            "ext": "mp4",
            "title": "Its Not Wrong if You Dont Cum Inside Your Stepsister",
            "duration": 1595,
            "upload_date": "20260923",
            "age_limit": 18,
            "uploader": "Xev Bellringer",
            "thumbnail": r"re:^https?://ic-",
        },
        "params": {"skip_download": True},
    }, {
        "url": "https://fhchannel.com/videos/wrong-cum-stepsister-jWz804",
        "only_matching": True,
    }, {
        # Short redirect host used by aggregator outbound links (e.g. iXXX).
        "url": "https://fhgte.com/videos/jWz804",
        "only_matching": True,
    }]

    # -- helpers ----------------------------------------------------------

    @staticmethod
    def _script_json(webpage, script_id):
        match = re.search(
            r'<script\b[^>]*\bid=["\']' + re.escape(script_id) +
            r'["\'][^>]*>(.*?)</script>', webpage, re.S | re.I)
        if not match:
            return None
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def _video_state(self, webpage):
        state = self._script_json(webpage, "view-state-data") or {}
        video = state.get("video")
        return video if isinstance(video, dict) else {}

    @staticmethod
    def _og(webpage, prop):
        patterns = (
            rf'<meta[^>]+property=["\']{re.escape(prop)}["\'][^>]+'
            rf'content="([^"]*)"',
            rf'<meta[^>]+content="([^"]*)"[^>]+'
            rf'property=["\']{re.escape(prop)}["\']',
        )
        for pattern in patterns:
            match = re.search(pattern, webpage, re.S | re.I)
            if match:
                return html.unescape(match.group(1)).strip()
        return None

    @staticmethod
    def _canonical(webpage):
        for pattern in (
                r'<link[^>]+rel=["\']canonical["\'][^>]+'
                r'href=["\']([^"\']+)["\']',
                r'<link[^>]+href=["\']([^"\']+)["\'][^>]+'
                r'rel=["\']canonical["\']'):
            match = re.search(pattern, webpage, re.S | re.I)
            if match:
                return html.unescape(match.group(1)).strip()
        return None

    @staticmethod
    def _title(webpage):
        for match in re.finditer(
                r"<h1\b[^>]*>(.*?)</h1>", webpage, re.S | re.I):
            title = _clean_text(match.group(1))
            if title and "verify your age" not in title.casefold():
                return title
        return None

    @staticmethod
    def _description(webpage):
        match = re.search(
            r'data-el-content-description\s*=\s*"([^"]*)"',
            webpage, re.S | re.I)
        if not match:
            match = re.search(
                r"data-el-content-description\s*=\s*'([^']*)'",
                webpage, re.S | re.I)
        if match:
            text = _clean_text(match.group(1))
            if text:
                return text
        return None

    @staticmethod
    def _trailer_url(webpage):
        for pattern in (
                r'<link[^>]+href=["\']([^"\']*/trailer/[^"\']*\.mp4)["\']',
                r'https://[^"\'<>\s]+?/trailer/[^"\'<>\s]+?\.mp4'):
            match = re.search(pattern, webpage, re.I)
            if match:
                value = match.group(1) if match.groups() else match.group(0)
                return html.unescape(value)
        return None

    @staticmethod
    def _published_date(webpage):
        match = re.search(
            r"Published:\s*(\d{1,2}[./-]\d{1,2}[./-]\d{4})",
            webpage, re.I)
        if not match:
            return None
        text = match.group(1)
        for fmt in ("%d.%m.%Y", "%d/%m/%Y", "%Y-%m-%d"):
            try:
                return datetime.datetime.strptime(
                    text, fmt).date().isoformat()
            except ValueError:
                continue
        return None

    @staticmethod
    def _category_container(webpage):
        match = re.search(
            r'<div\b[^>]*class=["\'][^"\']*'
            r'video-info-details__categories[^"\']*["\'][^>]*>',
            webpage, re.I)
        if not match:
            return ""
        start = match.end()
        end = webpage.find("</div>", start)
        return webpage[start:end if end != -1 else start + 30000]

    def _categories(self, webpage):
        names = []
        seen = set()
        container = self._category_container(webpage)
        for match in re.finditer(
                r'<a\b([^>]*)>(.*?)</a>', container, re.S | re.I):
            attrs, inner = match.group(1), match.group(2)
            href = re.search(r'href=["\']([^"\']+)["\']', attrs, re.I)
            path = urllib.parse.urlsplit(
                href.group(1) if href else "").path
            if not path.startswith(("/c/", "/categories/", "/tags/")):
                continue
            name = _clean_text(inner)
            key = name.casefold()
            if name and key not in seen:
                seen.add(key)
                names.append(name)
        return names

    def _studio(self, webpage, video, base_url):
        name = _clean_text(video.get("studioName"))
        url = _absolute_url(video.get("studioUrl"), base_url)
        if name:
            return name, url
        match = re.search(
            r'<a\b[^>]*class=["\'][^"\']*video-info-details__studio-link'
            r'[^"\']*["\'][^>]*>(.*?)</a>', webpage, re.S | re.I)
        if match:
            href = re.search(
                r'href=["\']([^"\']+)["\']', match.group(0), re.I)
            return (
                _clean_text(match.group(1)),
                _absolute_url(href.group(1) if href else None, base_url))
        return None, None

    # -- extraction -------------------------------------------------------

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        slug = mobj.group("slug")
        shortid = mobj.group("shortid") or mobj.group("shortid_only")
        host = (urllib.parse.urlsplit(url).hostname or "faphouse.com").lower()
        if not host.endswith(("faphouse.com", "fhchannel.com", "fhgte.com")):
            host = "faphouse.com"
        if slug:
            page_url = f"https://{host}/videos/{slug}-{shortid}"
        else:
            # Some shared links use only the short id, e.g. /videos/5May77.
            page_url = f"https://{host}/videos/{shortid}"

        # The signed trailer preload link is occasionally missing from a
        # cached edge response.  Retry the HTML a few times (never the media)
        # with a cache-buster until it appears.
        webpage = None
        trailer = None
        for attempt in range(4):
            request_url = page_url if attempt == 0 else (
                f"{page_url}?fhcb={attempt}")
            webpage = self._download_webpage(
                request_url, shortid,
                note=("Downloading video page" if attempt == 0
                      else "Retrying video page for trailer URL"),
                headers={"Referer": f"https://{host}/"},
                impersonate="chrome")
            trailer = self._trailer_url(webpage)
            if trailer:
                break

        video = self._video_state(webpage)

        title = (
            _clean_text(video.get("title"))
            or self._title(webpage)
            or self._og(webpage, "og:title"))
        if not title:
            raise ExtractorError(
                "Unable to extract video title", expected=True)
        title = re.sub(
            r"(?i)\s+on\s+(?:FapHouse|FHChannel)(?:\.com)?\s*$",
            "", title).strip()

        description = self._description(webpage)
        if not description:
            candidate = self._og(webpage, "og:description")
            if candidate and _normalize(candidate) != _normalize(title):
                description = candidate
        if _normalize(description) == _normalize(title):
            description = None

        thumbnail = self._og(webpage, "og:image")
        if not thumbnail:
            match = re.search(
                r'<link[^>]+href=["\']([^"\']+)["\'][^>]+as=["\']image["\']',
                webpage, re.I)
            thumbnail = match.group(1) if match else None
        thumbnail = _absolute_url(thumbnail, page_url)

        upload_date = None
        timestamp = unified_timestamp(video.get("publishedAt"))
        if timestamp is None:
            timestamp = unified_timestamp(self._published_date(webpage))
        if timestamp is not None:
            upload_date = datetime.datetime.fromtimestamp(
                timestamp, datetime.timezone.utc).strftime("%Y%m%d")

        duration = int_or_none(video.get("duration"))
        if duration is None:
            match = re.search(
                r'<span[^>]+class=["\'][^"\']*'
                r'video-info-details__video-duration[^"\']*["\'][^>]*>'
                r'(.*?)</span>', webpage, re.S | re.I)
            duration = _parse_iso_duration(
                _clean_text(match.group(1)) if match else None)

        cast = []
        seen = set()
        names = video.get("pornstarNames") or []
        if isinstance(names, str):
            names = [names]
        if isinstance(names, list):
            for value in names:
                name = _clean_text(value)
                key = name.casefold()
                if name and key not in seen:
                    seen.add(key)
                    cast.append(name)

        studio, studio_url = self._studio(webpage, video, page_url)
        categories = self._categories(webpage)

        canonical = self._canonical(webpage)
        webpage_url = _absolute_url(canonical or page_url, page_url) or page_url

        video_id = video.get("videoId")
        if video_id is None:
            match = re.search(r'"videoId"\s*:\s*(\d+)', webpage)
            video_id = match.group(1) if match else shortid

        info = {
            "id": str(video_id),
            "display_id": shortid,
            "title": title,
            "formats": [],
            "age_limit": 18,
            "webpage_url": webpage_url,
            "thumbnail": thumbnail,
            "description": description,
            "duration": duration,
            "upload_date": upload_date,
            "timestamp": timestamp,
            "cast": cast or None,
            "categories": categories or None,
            "tags": categories or None,
        }
        if studio:
            info["uploader"] = studio
        if studio_url:
            info["uploader_url"] = studio_url

        if not trailer:
            raise ExtractorError(_NO_PUBLIC_MEDIA, expected=True)

        height = None
        height_match = re.search(
            r"/trailer/(\d+)\.mp4", trailer, re.I)
        if height_match:
            height = int(height_match.group(1))

        ext = determine_ext(
            urllib.parse.urlsplit(trailer).path) or "mp4"
        format_note = "Free public trailer/preview"
        if height:
            format_note += f" ({height}p)"
        format_note += "; full video is purchase-gated"
        fmt = {
            "url": trailer,
            "format_id": f"trailer-{height}p" if height else "trailer",
            "format_note": format_note,
            "ext": ext,
            "protocol": "https",
            "http_headers": {
                "Referer": page_url,
                "User-Agent": _USER_AGENT,
            },
        }
        if height:
            fmt["height"] = height
            fmt["preference"] = -10
        info["formats"] = [fmt]
        return info

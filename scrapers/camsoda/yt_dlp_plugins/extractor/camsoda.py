"""yt-dlp extractor plugin for CamSoda recorded clips and free videos.

The bundled yt-dlp ``CamsodaIE`` extractor handles live cam rooms.  Its URL
pattern also matches CamSoda's longer recorded-video paths as a one-segment
model name, so these plugins add the recorded clip and free porn pages and
read the ``__PRELOADED_STATE__`` JSON the React app embeds:

* ``/porn/video/<slug>`` - free exclusive videos with a public HLS manifest.
* ``/<model>/media/<slug>/<id>`` - recorded model clips.  Free clips expose
  direct/ HLS items in the page state; token-priced clips expose only a
  preview and are reported as unavailable instead of downloading a paid item.
"""

from __future__ import annotations

import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, int_or_none, parse_iso8601

__all__ = ["CamsodaClipIE", "CamsodaVideoIE"]


def _preloaded_state(webpage):
    match = re.search(
        r'<script[^>]*id=["\']__PRELOADED_STATE__["\'][^>]*>(.*?)</script>',
        webpage or "", re.S | re.I)
    if not match:
        return {}
    try:
        data = json.loads(match.group(1))
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _tag_list(value):
    if isinstance(value, dict):
        values = [item for item in value.values() if isinstance(item, str)]
    elif isinstance(value, list):
        values = [
            str(item.get("name") or item.get("title") or "")
            if isinstance(item, dict) else str(item)
            for item in value]
    else:
        values = []
    seen = set()
    result = []
    for value in values:
        text = " ".join(str(value or "").split())
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def _upload_date(value):
    timestamp = parse_iso8601(str(value or ""))
    if timestamp is None:
        return None, None
    import datetime
    return (
        datetime.datetime.fromtimestamp(
            timestamp, datetime.timezone.utc).strftime("%Y%m%d"),
        int(timestamp),
    )


class _CamsodaRecordedBase(InfoExtractor):
    def _download_page(self, url, video_id):
        return self._download_webpage(url, video_id)


class CamsodaVideoIE(_CamsodaRecordedBase):
    IE_NAME = "camsoda:video"
    _VALID_URL = (
        r"https?://(?:www\.)?camsoda\.com/porn/video/(?P<id>[^/?#]+)/?")
    _TESTS = [
        {
            "url": (
                "https://www.camsoda.com/porn/video/"
                "kyler_quinn_loves_big_black_cock"),
            "info_dict": {
                "id": "kyler_quinn_loves_big_black_cock",
                "title": "Kyler Quinn Loves Big Black Cock",
                "duration": 598,
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]

    def _real_extract(self, url):
        slug = self._match_id(url)
        webpage = self._download_page(url, slug)
        state = _preloaded_state(webpage)
        container = (
            (state.get("freePorn") or {}).get("video")
            if isinstance(state.get("freePorn"), dict) else {})
        item = (
            container.get("video")
            if isinstance(container, dict)
            and isinstance(container.get("video"), dict) else {})
        if not item:
            raise ExtractorError(
                "No free video metadata found on the CamSoda page",
                expected=True)

        manifests = []
        hls = item.get("video_url_hls")
        if isinstance(hls, str) and hls.strip():
            manifests.append(hls.strip())
        for manifest in manifests:
            formats = self._extract_m3u8_formats(
                manifest, slug, "mp4", m3u8_id="hls", fatal=False)
            if formats:
                break
        else:
            formats = []

        if not formats:
            raise ExtractorError(
                "No HLS manifest found on the CamSoda free-video page",
                expected=True)

        upload_date, timestamp = _upload_date(item.get("created_at"))
        info = {
            "id": str(item.get("id") or slug),
            "title": item.get("title") or slug,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
        }
        if item.get("thumb_url"):
            info["thumbnail"] = item["thumb_url"]
        duration = int_or_none(item.get("duration_in_second"))
        if duration is not None:
            info["duration"] = duration
        if upload_date:
            info["upload_date"] = upload_date
        if timestamp is not None:
            info["timestamp"] = timestamp
        tags = _tag_list(item.get("tagList"))
        if tags:
            info["tags"] = tags
        models = item.get("modelList")
        if isinstance(models, list):
            cast = [
                model.get("displayName") or model.get("username")
                for model in models if isinstance(model, dict)
            ]
            cast = [name for name in cast if name]
            if cast:
                info["cast"] = cast
        return info


class CamsodaClipIE(_CamsodaRecordedBase):
    IE_NAME = "camsoda:clip"
    _VALID_URL = (
        r"https?://(?:www\.)?camsoda\.com/(?P<user>[\w.-]+)/media/"
        r"(?P<slug>[^/?#]+)/(?P<id>\d+)/?")
    _TESTS = [
        {
            "url": (
                "https://www.camsoda.com/jessiemegan/media/"
                "flash-tits-in-public/6179272"),
            "info_dict": {
                "id": "6179272",
                "title": "FLASH TITS IN PUBLIC",
                "duration": 67,
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]

    def _real_extract(self, url):
        media_id = self._match_id(url)
        webpage = self._download_page(url, media_id)
        state = _preloaded_state(webpage)
        page = state.get("mediaItemPage")
        media = page.get("media") if isinstance(page, dict) else None
        if not isinstance(media, dict):
            media = {}

        items = media.get("items")
        access_type = str(media.get("access_type") or "").casefold()
        token_price = int_or_none(media.get("token_price")) or 0
        if not isinstance(items, list) or not items or (
                token_price > 0 and access_type != "free"):
            raise ExtractorError(
                "CamSoda clip is token-priced and exposes only a preview",
                expected=True)

        item = next(
            (entry for entry in items if isinstance(entry, dict)), {})
        manifests = []
        for key in ("hls_url", "hls_abr_url"):
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                manifests.append(value.strip())
        formats = []
        for manifest in manifests:
            formats.extend(self._extract_m3u8_formats(
                manifest, media_id, "mp4", m3u8_id="hls", fatal=False))
        if not formats:
            direct = item.get("url")
            if isinstance(direct, str) and direct.strip():
                formats.append({
                    "url": direct.strip(),
                    "ext": "mp4",
                    "format_id": "http",
                })
        if not formats:
            raise ExtractorError(
                "No downloadable media found on the CamSoda clip page",
                expected=True)

        upload_date, timestamp = _upload_date(
            media.get("created_at_iso8601") or media.get("created_at"))
        info = {
            "id": str(media.get("id") or media_id),
            "title": media.get("name") or media_id,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
            "http_headers": {"Referer": url},
        }
        description = media.get("description")
        if isinstance(description, str) and description.strip():
            info["description"] = description.strip()
        if media.get("thumbnail_url"):
            info["thumbnail"] = media["thumbnail_url"]
        duration = int_or_none(media.get("duration"))
        if duration is not None:
            info["duration"] = duration
        if upload_date:
            info["upload_date"] = upload_date
        if timestamp is not None:
            info["timestamp"] = timestamp
        uploader = media.get("user_display_name")
        if uploader:
            info["uploader"] = uploader
        username = media.get("username") or media.get("user_slug")
        if username:
            info["uploader_id"] = username
        tags = _tag_list(media.get("tagged") or media.get("tags"))
        if tags:
            info["tags"] = tags
        return info

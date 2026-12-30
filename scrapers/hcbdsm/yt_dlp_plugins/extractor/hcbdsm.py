# SPDX-License-Identifier: AGPL-3.0-or-later
"""yt-dlp extractor for hcBDSM scene and embed pages.

hcBDSM is a Next.js BDSM tube backed by its own public JSON API.  A page at
``https://hcbdsm.com/video/<id>/<slug>/`` (or its ``/embed/<id>/`` player)
resolves to:

    GET https://hcbdsm.com/api/videos/<id>

The API response carries the title, description, poster, duration, publish
date, categories, tags, models and the directly downloadable MP4 URL, so the
extractor only needs that single JSON request instead of parsing the Next.js
HTML player markup.
"""

from __future__ import annotations

import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError, determine_ext, int_or_none, parse_duration, unified_timestamp,
)

__all__ = ["HCBDSMIE"]

API_BASE = "https://hcbdsm.com/api/videos"
BASE_URL = "https://hcbdsm.com/"


def _clean_text(value):
    if value is None:
        return None
    text = re.sub(r"<[^>]+>", " ", str(value))
    text = re.sub(r"\s+", " ", text).strip()
    return text or None


def _absolute(value, base=BASE_URL):
    text = str(value or "").strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _duration(value):
    if isinstance(value, bool) or value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        total = int(round(float(value)))
        return total if total > 0 else None
    return parse_duration(str(value))


class HCBDSMIE(InfoExtractor):
    IE_NAME = "hcbdsm"
    _VALID_URL = (
        r"https?://(?:www\.)?hcbdsm\.com/"
        r"(?:video|embed)/(?P<id>\d+)(?:/[^/?#]*)?/?(?:[?#].*)?$"
    )
    _TESTS = [
        {
            "url": (
                "https://hcbdsm.com/video/21201/"
                "dominating-chanel-preston-with-james-deen-and-isis-love/"
            ),
            "info_dict": {
                "id": "21201",
                "title": (
                    "Dominating Chanel Preston with James Deen and Isis Love"
                ),
                "ext": "mp4",
                "duration": 5139,
                "upload_date": "20251103",
                "age_limit": 18,
                "cast": ["Isis Love", "Chanel Preston", "James Deen"],
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://hcbdsm.com/embed/21201/",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        payload = self._download_json(
            "{}/{}".format(API_BASE, video_id), video_id,
            note="Downloading video metadata",
            headers={"Referer": BASE_URL})
        data = (
            payload.get("data")
            if isinstance(payload, dict) and isinstance(payload.get("data"), dict)
            else payload
        )
        if not isinstance(data, dict):
            raise ExtractorError("Unexpected video metadata response", expected=True)

        title = _clean_text(data.get("title"))
        if not title:
            raise ExtractorError("Could not find the video title", expected=True)

        source = _absolute(data.get("mp4"), BASE_URL)
        if not source:
            raise ExtractorError(
                "No downloadable video source found", expected=True)

        path = _clean_text(data.get("path"))
        webpage_url = _absolute(path, BASE_URL) if path else url
        thumbnail = _absolute(
            data.get("cover") or data.get("hero_image") or data.get("cover_alt"),
            webpage_url)

        published = str(
            data.get("published_at") or data.get("uploaded_at") or "").strip()
        upload_date = None
        match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", published)
        if match:
            upload_date = "".join(match.groups())

        tags = []
        seen_tags = set()
        for key in ("categories", "tags"):
            for item in data.get(key) or []:
                name = _clean_text(
                    item.get("name") if isinstance(item, dict) else item)
                if name and name.casefold() not in seen_tags:
                    seen_tags.add(name.casefold())
                    tags.append(name)

        cast = []
        seen_cast = set()
        for item in data.get("models") or []:
            if not isinstance(item, dict):
                continue
            name = _clean_text(item.get("name"))
            if name and name.casefold() not in seen_cast:
                seen_cast.add(name.casefold())
                cast.append(name)

        site = data.get("site")
        channel = (
            _clean_text(site.get("name"))
            if isinstance(site, dict) else _clean_text(site)
        )

        ext = determine_ext(source, "mp4") or "mp4"
        if ext == "unknown_video":
            ext = "mp4"

        return {
            "id": str(data.get("id") or video_id),
            "title": title,
            "description": _clean_text(data.get("description")),
            "thumbnail": thumbnail,
            "upload_date": upload_date,
            "timestamp": unified_timestamp(published) if published else None,
            "duration": _duration(data.get("duration")),
            "view_count": int_or_none(data.get("views")),
            "age_limit": 18,
            "cast": cast or None,
            "tags": tags or None,
            "channel": channel,
            "webpage_url": webpage_url,
            "formats": [{
                "url": source,
                "ext": ext,
                "format_id": "mp4",
                "http_headers": {"Referer": webpage_url},
            }],
        }

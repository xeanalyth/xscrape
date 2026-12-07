"""yt-dlp extractor plugin for teentuber.xxx.

Scene pages expose a schema.org ``VideoObject`` with a direct signed MP4
``contentUrl``. The site also accepts legacy ``/v/<id>/<slug>`` and
``/embed/<id>/`` forms.
"""

from __future__ import annotations

import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    parse_duration,
    url_or_none,
)

__all__ = ["TeenTuberIE"]

_JSON_LD_RE = re.compile(
    r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)


def _json_ld_items(webpage):
    items = []
    for match in _JSON_LD_RE.finditer(webpage):
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            continue
        graph = data.get("@graph") if isinstance(data, dict) else None
        candidates = graph if isinstance(graph, list) else (
            data if isinstance(data, list) else [data])
        items.extend(item for item in candidates if isinstance(item, dict))
    return items


def _typed_item(webpage, wanted):
    return next(
        (item for item in _json_ld_items(webpage)
         if str(item.get("@type") or "").casefold() == wanted.casefold()),
        {},
    )


def _clean(value):
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return " ".join(text.split())


class TeenTuberIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?teentuber\.xxx/"
        r"(?:v-nook|v|embed)/(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.teentuber.xxx/v-nook/601548/"
                "daddy-i-want-you-to-fuck-your"
            ),
            "info_dict": {
                "id": "601548",
                "ext": "mp4",
                "title": (
                    "Daddy i want you to fuck your goddaughter on "
                    "mommy's bed right now"
                ),
                "upload_date": "20260423",
                "duration": 738,
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://www.teentuber.xxx/embed/601548/",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        video = _typed_item(webpage, "VideoObject")

        content_url = url_or_none(video.get("contentUrl"))
        if not content_url:
            embed_url = f"https://www.teentuber.xxx/embed/{video_id}/"
            if embed_url != url:
                embed_page = self._download_webpage(
                    embed_url, video_id, note="Downloading embed page",
                    fatal=False)
                if embed_page:
                    video = _typed_item(embed_page, "VideoObject") or video
                    content_url = url_or_none(video.get("contentUrl"))
        if not content_url:
            raise ExtractorError(
                "No downloadable video file found", expected=True)

        title = _clean(
            video.get("name")
            or self._og_search_title(webpage, default=None)
            or f"TeenTuber {video_id}"
        )
        description = _clean(video.get("description") or "") or None
        if description and description.casefold() == title.casefold():
            description = None

        upload_date = None
        match = re.match(
            r"(\d{4})-(\d{2})-(\d{2})", str(video.get("uploadDate") or ""))
        if match:
            upload_date = "".join(match.groups())

        thumbnail = video.get("thumbnailUrl")
        if isinstance(thumbnail, list):
            thumbnail = next((item for item in thumbnail if item), None)
        if thumbnail and str(thumbnail).startswith("//"):
            thumbnail = "https:" + str(thumbnail)

        tags = []
        for name in str(video.get("keywords") or "").split(","):
            name = _clean(name)
            if name and name not in tags:
                tags.append(name)

        return {
            "id": video_id,
            "title": title,
            "formats": [{
                "url": content_url,
                "format_id": "source",
                "ext": "mp4",
                "http_headers": {"Referer": url},
            }],
            "age_limit": 18,
            "webpage_url": url,
            "thumbnail": url_or_none(thumbnail),
            "description": description,
            "duration": parse_duration(video.get("duration")),
            "upload_date": upload_date,
            "tags": tags or None,
        }

"""yt-dlp extractor plugin for noaporn.com.

Noa Porn indexes videos hosted by Pornhub and XVideos.  Scene pages embed the
video record in the Angular SSR ``ng-state`` JSON block (and a schema.org
``VideoObject`` JSON-LD block).  The player uses the source ``embedId`` to
build the iframe URL:

* ``source == "xvideos"`` -> ``https://www.xvideos.com/embedframe/<id>``
* otherwise -> ``https://www.pornhub.com/embed/<id>``

This plugin reads the record and delegates to the bundled extractor for the
source site via ``url_transparent``.
"""

from __future__ import annotations

import json
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    parse_duration,
    url_or_none,
    urljoin,
)

__all__ = ["NoaPornIE"]

_NG_STATE_RE = re.compile(
    r'<script\b[^>]*\bid=["\']ng-state["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)
_JSON_LD_RE = re.compile(
    r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)


def _clean(value):
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return " ".join(text.split())


def _ng_video(webpage):
    """Return the video record from the SSR ``ng-state`` JSON, if present."""
    match = _NG_STATE_RE.search(webpage or "")
    if not match:
        return {}
    try:
        state = json.loads(match.group(1).strip(), strict=False)
    except (TypeError, ValueError):
        return {}
    if not isinstance(state, dict):
        return {}
    for value in state.values():
        if not isinstance(value, dict):
            continue
        body = value.get("b")
        if isinstance(body, dict) and isinstance(body.get("video"), dict):
            return body["video"]
    return {}


def _json_ld_video(webpage):
    for match in _JSON_LD_RE.finditer(webpage or ""):
        try:
            data = json.loads(match.group(1).strip(), strict=False)
        except (TypeError, ValueError):
            continue
        items = data if isinstance(data, list) else [data]
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            items = data["@graph"]
        for item in items:
            if isinstance(item, dict) and str(
                    item.get("@type") or "").casefold() == "videoobject":
                return item
    return {}


def _embed_url(source, embed_id, json_ld):
    source = _clean(source).casefold()
    if source == "xvideos":
        return f"https://www.xvideos.com/embedframe/{embed_id}"
    if source == "pornhub":
        return f"https://www.pornhub.com/embed/{embed_id}"
    fallback = url_or_none(json_ld.get("embedUrl"))
    if fallback:
        return fallback
    if embed_id:
        return f"https://www.pornhub.com/embed/{embed_id}"
    return None


class NoaPornIE(InfoExtractor):
    IE_NAME = "noaporn"
    _VALID_URL = (
        r"https?://(?:www\.)?noaporn\.com/video/"
        r"(?P<id>[A-Za-z0-9]+)(?:/[^/?#]*)?/?(?:[?#].*)?$"
    )
    _TESTS = [
        {
            "url": (
                "https://noaporn.com/video/ph6070570eadfbe/"
                "biphoria-anything-goes-at-couple-s-first-bisexual-orgy-party"
            ),
            "info_dict": {
                "id": "ph6070570eadfbe",
                "ext": "mp4",
                "title": (
                    "BiPhoria - Anything Goes At Couple's First "
                    "Bisexual Orgy Party"
                ),
                "duration": 923,
                "upload_date": "20210409",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        video = _ng_video(webpage)
        json_ld = _json_ld_video(webpage)

        embed_id = _clean(video.get("embedId")) or video_id
        title = _clean(
            video.get("title")
            or json_ld.get("name")
            or self._og_search_title(webpage, default=None)
            or f"Noa Porn {video_id}"
        )
        source = video.get("source")
        source_url = _embed_url(source, embed_id, json_ld)
        if not source_url:
            raise ExtractorError(
                "Noa Porn page does not expose a source embed URL",
                expected=True)
        if urllib.parse.urlsplit(source_url).hostname in (
                "noaporn.com", "www.noaporn.com"):
            raise ExtractorError(
                "Noa Porn page points back to itself", expected=True)

        upload_date = None
        match = re.match(
            r"(\d{4})-(\d{2})-(\d{2})",
            str(video.get("publishedAt") or json_ld.get("uploadDate") or ""))
        if match:
            upload_date = "".join(match.groups())

        thumbnail = (
            video.get("thumbWeb")
            or video.get("thumbMobile")
            or json_ld.get("thumbnailUrl")
        )
        if isinstance(thumbnail, list):
            thumbnail = next((item for item in thumbnail if item), None)

        duration = parse_duration(video.get("duration"))
        if duration is None:
            duration = parse_duration(json_ld.get("duration"))

        page_url = self._og_search_url(webpage, default=None) or url
        return self.url_result(
            source_url,
            url_transparent=True,
            video_id=embed_id,
            video_title=title,
            webpage_url=page_url,
            thumbnail=url_or_none(urljoin(page_url, thumbnail))
            if thumbnail else None,
            duration=duration,
            upload_date=upload_date,
            age_limit=18,
        )

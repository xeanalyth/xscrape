"""yt-dlp extractor plugin for the Reptyle/TeamSkeet/Gamma network.

Movie pages embed a Cloudflare Stream video id in schema.org JSON-LD. The tour
player resolves it through the network's public stream endpoint:

    https://sstg2.psmcode.com/?videoId=<id>&provider=auto

which returns a signed HLS URL. This is the free public trailer, not the
members-only full scene.
"""

from __future__ import annotations

import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    url_or_none,
)

__all__ = ["ReptyleIE"]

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
    text = re.sub(r"(?i)<\s*/?\s*(?:br|p)\s*/?\s*>", "\n", str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _stream_id(webpage, video):
    embed = video.get("embedUrl") or ""
    match = re.search(
        r"(?:iframe\.)?videodelivery\.net/([A-Za-z0-9]+)", str(embed))
    if match:
        return match.group(1)
    match = re.search(r'"videoSrc"\s*:\s*"([A-Za-z0-9]+)"', webpage)
    if match:
        return match.group(1)
    match = re.search(
        r"&quot;videoSrc&quot;:\[0,&quot;([A-Za-z0-9]+)&quot;", webpage)
    return match.group(1) if match else None


class ReptyleIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?(?:analmom|app\.reptyle|badmilfs|bbcparadise|bffs|blackvalleygirls|dadcrush|daughterswap|dyked|exxxtrasmall|familystrokes|fostertapes|freakyfembots|freeuse|freeusefantasy|freeusemilf|gingerpatch|hijabhookup|hijabmylfs|innocenthigh|latinateam|littleasians|lusthd|momswap|mormongirlz|mybabysittersclub|mylf|mylfdom|notmygrandpa|pervdoctor|pervmom|pervnana|pervprincipal|pervtherapy|pervz|povlife|shoplyfter|shoplyftermylf|sislovesme|sisswap|stayhomepov|stepsiblings|swappz|teamskeet|teencurves|teenpies|teensloveanal|teensloveblackcocks|thickumz|tinysis|usepov)\.com/movies/(?P<id>[^/?#]+)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.teamskeet.com/movies/"
                "extreme-makeover-stepbro-edition"
            ),
            "info_dict": {
                "id": "extreme-makeover-stepbro-edition",
                "title": "Extreme Makeover Stepbro Edition",
                "ext": "mp4",
                "upload_date": "20180324",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://www.mylf.com/movies/doctor",
            "only_matching": True,
        },
        {
            "url": "https://www.teamskeet.com/movies/some-other-scene",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        slug = self._match_id(url)
        webpage = self._download_webpage(url, slug)
        video = _typed_item(webpage, "VideoObject")
        stream_id = _stream_id(webpage, video)
        if not stream_id:
            raise ExtractorError(
                "Could not find the Cloudflare Stream video id", expected=True)

        base = url.split("/", 3)
        origin = "/".join(base[:3])
        stream = self._download_json(
            "https://sstg2.psmcode.com/",
            slug, note="Downloading trailer stream info",
            query={"videoId": stream_id, "provider": "auto"},
            headers={
                "Origin": origin,
                "Referer": origin + "/",
            },
        )
        stream_url = stream.get("url") if isinstance(stream, dict) else None
        if not url_or_none(stream_url):
            raise ExtractorError(
                "The stream endpoint returned no playable URL", expected=True)

        formats = self._extract_m3u8_formats(
            stream_url, slug, "mp4", m3u8_id="hls", live=False,
            note="Downloading trailer formats")
        for fmt in formats:
            fmt["format_note"] = "Free public trailer"

        title = _clean(
            video.get("name")
            or self._og_search_title(webpage, default=None)
            or f"Reptyle {slug}"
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

        cast = []
        for actor in video.get("actor") or []:
            if isinstance(actor, dict):
                name = _clean(actor.get("name"))
                if name and name not in cast:
                    cast.append(name)

        tags = []
        for name in video.get("genre") or []:
            name = _clean(name)
            if name and name.casefold() != "null" and name not in tags:
                tags.append(name)

        return {
            "id": slug,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
            "thumbnail": url_or_none(thumbnail),
            "description": description,
            "upload_date": upload_date,
            "cast": cast or None,
            "tags": tags or None,
            "uploader": "Reptyle",
        }

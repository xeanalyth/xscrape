"""yt-dlp extractor plugin for waybig.com.

WAYBIG serves its teaser clips as direct MP4 files.  Tube pages, blog review
posts and embed pages all expose the source in a ``<video>`` or ``<source>``
tag; newer blog posts may only include an ``/embed/<id>`` iframe, so the
extractor follows that embed page to find the MP4.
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

__all__ = ["WayBigIE"]

_JSON_LD_RE = re.compile(
    r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)
_VIDEO_SOURCE_RE = re.compile(
    r'<(?:video|source)\b[^>]*\bsrc=["\']([^"\']+\.mp4[^"\']*)["\']',
    re.S | re.I)
_VIDEO_POSTER_RE = re.compile(
    r'<video\b[^>]*\bposter=["\']([^"\']+)["\']', re.S | re.I)
_EMBED_IFRAME_RE = re.compile(
    r'<iframe\b[^>]*\bsrc=["\']([^"\']*/embed/(\d+)[^"\']*)["\']',
    re.S | re.I)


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


def _extract_id(url):
    path = urllib.parse.urlsplit(url).path or ""
    for pattern, kind in (
            (r"^/video/(?:[^/?#]+-)(\d+)\.html$", "video"),
            (r"^/embed/(\d+)/?$", "embed"),
            (r"^/blog/\d{4}/\d{2}/\d{2}/([^/?#]+)/?$", "blog")):
        match = re.match(pattern, path, re.I)
        if match:
            return match.group(1), kind
    return "", ""


def _video_source(webpage):
    match = _VIDEO_SOURCE_RE.search(webpage)
    if match:
        return match.group(1)
    return ""


def _embed_url(webpage):
    match = _EMBED_IFRAME_RE.search(webpage)
    if not match:
        return ""
    src = match.group(1)
    if src.startswith("//"):
        src = "https:" + src
    return src


class WayBigIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?waybig\.com/"
        r"(?:video/(?:[^/?#]+-)?\d+\.html|embed/\d+|"
        r"blog/\d{4}/\d{2}/\d{2}/[^/?#]+)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.waybig.com/blog/2017/09/19/"
                "american-college-sex-galen-rockys-bi-three-way-bareback/"
            ),
            "info_dict": {
                "id": "108361",
                "title": (
                    "American College Sex: Galen & Rocky's Bi Three Way "
                    "(Bareback)"
                ),
                "ext": "mp4",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": (
                "https://www.waybig.com/video/"
                "ander-gets-showered-rocky-tate-tops-noah-knox-"
                "corbin-fisher-496183.html"
            ),
            "info_dict": {
                "id": "496183",
                "title": "Ander Gets Showered: Rocky Tate Tops Noah Knox",
                "ext": "mp4",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://www.waybig.com/embed/496183",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        raw_id, kind = _extract_id(url)
        if not raw_id:
            raise ExtractorError("Unsupported WAYBIG URL", expected=True)
        video_id = raw_id
        webpage = self._download_webpage(url, raw_id)

        page_url = self._og_search_url(webpage, default=None) or url
        source_url = _video_source(webpage)
        if not source_url:
            embed_url = _embed_url(webpage)
            if embed_url:
                embed_page = self._download_webpage(
                    embed_url, raw_id, note="Downloading embed player")
                source_url = _video_source(embed_page)
        if not source_url:
            raise ExtractorError(
                "Unable to find the WAYBIG video source", expected=True)
        source_url = urljoin(page_url, source_url)

        video_ld = _typed_item(webpage, "VideoObject")
        article_ld = _typed_item(webpage, "Article")
        title = _clean(
            video_ld.get("name")
            or self._html_search_regex(
                r'<h1[^>]*>(.*?)</h1>', webpage, "title", default=None)
            or self._og_search_title(webpage, default=None)
            or f"WAYBIG video {raw_id}"
        )
        title = re.sub(r"\s+-\s+WAYBIG\s*$", "", title).strip()

        description = _clean(
            video_ld.get("description")
            or article_ld.get("description")
            or self._og_search_description(webpage, default=None)
            or self._html_search_meta("description", webpage, default=None)
        ) or None

        thumbnail = video_ld.get("thumbnailUrl")
        if isinstance(thumbnail, list):
            thumbnail = next((item for item in thumbnail if item), None)
        if not thumbnail:
            thumbnail = self._og_search_thumbnail(webpage, default=None)
        if not thumbnail:
            match = _VIDEO_POSTER_RE.search(webpage)
            thumbnail = match.group(1) if match else None
        thumbnail = url_or_none(urljoin(page_url, thumbnail)) if thumbnail else None

        upload_date = None
        raw_date = str(
            video_ld.get("uploadDate")
            or article_ld.get("datePublished")
            or ""
        )
        match = re.match(r"(\d{4})-(\d{2})-(\d{2})", raw_date)
        if match:
            upload_date = "".join(match.groups())

        duration = parse_duration(video_ld.get("duration"))
        if not duration:
            for match in re.finditer(
                    r'<div[^>]*class="[^"]*info-elem[^"]*"[^>]*>(.*?)</div>',
                    webpage, re.S | re.I):
                text = _clean(match.group(1))
                if re.fullmatch(r"\d+(?::\d+)+", text):
                    duration = parse_duration(text)
                    if duration:
                        break

        # Blog post IDs are used as the scene id when the WordPress post id is
        # available; tube/embed pages use the numeric video id.
        if kind == "blog":
            match = (re.search(r'"postId"\s*:\s*(\d+)', webpage)
                     or re.search(r'\bmore-(\d+)\b', webpage))
            if match:
                video_id = match.group(1)

        format_info = {
            "url": source_url,
            "ext": "mp4",
        }
        height_match = re.search(
            r'<span[^>]*class="[^"]*resolution[^"]*"[^>]*>(\d{3,4})p</span>',
            webpage, re.I)
        if height_match:
            format_info["height"] = int(height_match.group(1))
            format_info["format_id"] = f"{height_match.group(1)}p"

        return {
            "id": video_id,
            "title": title,
            "formats": [format_info],
            "webpage_url": page_url,
            "thumbnail": thumbnail,
            "description": description,
            "upload_date": upload_date,
            "duration": duration,
            "age_limit": 18,
        }

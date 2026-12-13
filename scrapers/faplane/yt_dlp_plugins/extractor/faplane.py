"""yt-dlp extractor for faplane.com scene links.

Faplane serves free scenes from its own CDN behind a small public JSON API.
The generic HTML5 extractor already finds the ``<video src>`` element, but it
reports a filename-derived title, no duration and no thumbnail.  This plugin
reads ``/api/v1/videos/<slug>`` for the real title, upload date, duration,
poster and MP4 source, and falls back to the scene page (schema.org
``VideoObject`` / OpenGraph tags) when the API is unavailable.

There is no bundled faplane extractor, so this plugin is the only IE for the
site.
"""

from __future__ import annotations

import json
import re
import urllib.parse

import html as _html

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    url_or_none,
)

__all__ = ["FaplaneIE"]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_SITE = "https://faplane.com"
_API = _SITE + "/api/v1/videos/"
_TITLE_SUFFIX_RE = re.compile(r"\s+[·|\-–]\s+Faplane\s*$", re.I)


def _clean_text(value):
    text = re.sub(r"(?is)<br\s*/?>", "\n", str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    return " ".join(_html.unescape(text).split())


def _clean_title(value):
    return _TITLE_SUFFIX_RE.sub("", _clean_text(value)).strip()


def _attr(tag, name):
    match = re.search(
        rf"\b{re.escape(name)}\s*=\s*([\"'])(.*?)\1", tag or "", re.S | re.I)
    return _clean_text(match.group(2)) if match else None


def _meta(text, *keys):
    for tag in re.findall(r"<meta\b[^>]*>", text or "", re.I):
        values = {
            (_attr(tag, "property") or "").lower(),
            (_attr(tag, "name") or "").lower(),
        }
        if values & {key.lower() for key in keys}:
            content = _attr(tag, "content")
            if content:
                return content
    return None


def _document_title(text):
    match = re.search(r"<title[^>]*>(.*?)</title>", text or "", re.S | re.I)
    return _clean_text(match.group(1)) if match else None


def _json_ld(text):
    for raw in re.findall(
            r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>',
            text or "", re.S | re.I):
        try:
            data = json.loads(raw.strip())
        except ValueError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict) and item.get("@type") == "VideoObject":
                return item
    return {}


def _upload_date(value):
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(value or ""))
    return "".join(match.groups()) if match else None


class FaplaneIE(InfoExtractor):
    IE_NAME = "faplane"
    IE_DESC = "faplane.com scene pages"
    _VALID_URL = r"""(?x)
        https?://(?:www\.)?faplane\.com/
        video/(?P<id>\d+)
        (?:/(?P<slug>[^/?#]+))?
        /?(?:[?#].*)?$
    """

    _TESTS = [{
        "url": (
            "https://faplane.com/video/142648/"
            "skinny-teenager-fucks-like-a-champ-5b544da4/"
        ),
        "info_dict": {
            "id": "142648",
            "title": "Skinny teenager fucks like a champ",
            "duration": 480,
            "upload_date": "20261029",
            "ext": "mp4",
            "thumbnail": (
                "https://b.trueamateurporn.org/thumbnails/"
                "5b544da4-2dc0-4ff2-bbb4-c9b8ec35ea3e/poster.jpg"
            ),
        },
        "params": {"skip_download": True},
    }, {
        "url": "https://www.faplane.com/video/142648",
        "only_matching": True,
    }]

    def _api_video(self, slug, video_id):
        """Return the public video object, or an empty dict."""
        if not slug:
            return {}
        try:
            data = self._download_json(
                _API + urllib.parse.quote(slug, safe=""), video_id,
                note="Downloading video metadata",
                headers={"Accept": "application/json", "User-Agent": _USER_AGENT},
                fatal=False)
        except ExtractorError:
            return {}
        return data if isinstance(data, dict) else {}

    def _page(self, url, video_id):
        return self._download_webpage(
            url, video_id, note="Downloading scene page",
            headers={
                "User-Agent": _USER_AGENT,
                "Accept": "text/html,application/xhtml+xml",
            })

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group("id")
        slug = mobj.group("slug") and urllib.parse.unquote(mobj.group("slug"))

        video = self._api_video(slug, video_id)
        page = None
        if not video.get("content_url"):
            page = self._page(url, video_id)
            ld = _json_ld(page)
            video = video or {}
            video.setdefault("title", ld.get("name") or _meta(
                page, "og:title", "twitter:title") or _document_title(page))
            video.setdefault("description", ld.get("description") or _meta(
                page, "og:description", "description"))
            video.setdefault(
                "thumbnail_url", ld.get("thumbnailUrl") or _meta(
                    page, "og:image", "twitter:image"))
            video.setdefault("created_at", ld.get("uploadDate"))
            video.setdefault(
                "content_url", ld.get("contentUrl") or _meta(
                    page, "og:video", "og:video:url"))
            if not video.get("content_url") and page:
                source = re.search(
                    r"<video\b[^>]*\bsrc=([\"'])(?P<src>[^\"']+)\1",
                    page, re.S | re.I)
                if source:
                    video["content_url"] = source.group("src")
            if not video.get("thumbnail_url") and page:
                source = re.search(
                    r"<video\b[^>]*\bposter=([\"'])(?P<src>[^\"']+)\1",
                    page, re.S | re.I)
                if source:
                    video["thumbnail_url"] = source.group("src")

        title = _clean_title(video.get("title"))
        if not title:
            raise ExtractorError(
                "Faplane page has no scene title", expected=True)

        content_url = url_or_none(video.get("content_url"))
        if not content_url:
            raise ExtractorError(
                "Faplane scene is not free or has no video source",
                expected=True)

        formats = [{
            "url": content_url,
            "format_id": "source",
            "ext": determine_ext(content_url, "mp4"),
            "width": int_or_none(video.get("width")),
            "height": int_or_none(video.get("height")),
        }]

        public_id = video.get("public_id")
        return {
            "id": str(public_id) if public_id not in (None, "") else video_id,
            "display_id": video.get("slug") or slug or video_id,
            "title": title,
            "description": _clean_text(video.get("description")) or None,
            "thumbnail": url_or_none(video.get("thumbnail_url")),
            "duration": int_or_none(video.get("duration_seconds")),
            "upload_date": _upload_date(video.get("created_at")),
            "webpage_url": url,
            "age_limit": 18,
            "formats": formats,
        }

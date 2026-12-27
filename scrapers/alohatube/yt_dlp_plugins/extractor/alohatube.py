"""yt-dlp extractor plugin for Alohatube outgoing links.

alohatube.com is an index/aggregator: every card links to
``/ktm/view.cgi?gid=<id>&u=<destination>`` and that URL returns an HTTP 302 to
the partner site.  This plugin reads the ``u`` parameter and delegates the
destination to yt-dlp.  Alohatube hosts no media itself.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/alohatube
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/alohatube/yt_dlp_plugins
"""

from __future__ import annotations

import hashlib
import html as _html
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.networking import Request
from yt_dlp.utils import ExtractorError, determine_ext

__all__ = ["AlohatubeIE"]

MEDIA_EXT_RE = re.compile(
    r"(?i)\.(?:mp4|m4v|webm|mov|mkv|flv|ts|m3u8)(?:$|\?)")


def _clean_text(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", _html.unescape(str(value))).strip() or None


def decode_target(url):
    """Return the destination URL stored in an Alohatube redirect link."""
    parsed = urllib.parse.urlsplit(str(url or ""))
    if "/ktm/view.cgi" not in parsed.path:
        return None
    query = urllib.parse.parse_qs(parsed.query)
    target = (query.get("u") or query.get("url") or [None])[0]
    if not target:
        return None
    target = _html.unescape(str(target)).strip()
    if not re.match(r"^https?://", target, re.I):
        return None
    return target


def needs_redirect_lookup(url):
    """True for a /ktm/view.cgi link with a gid but no destination param."""
    parsed = urllib.parse.urlsplit(str(url or ""))
    if "/ktm/view.cgi" not in parsed.path:
        return False
    query = urllib.parse.parse_qs(parsed.query)
    if query.get("u") or query.get("url"):
        return False
    return bool(query.get("gid"))


def _title_from_url(url):
    path = urllib.parse.urlsplit(url).path
    slug = path.rstrip("/").rsplit("/", 1)[-1]
    slug = re.sub(r"(?i)\.(?:html?|php|aspx?|mp4|m3u8)$", "", slug)
    slug = re.sub(r"^\d+[-_]?", "", slug)
    slug = slug.replace("-", " ").replace("_", " ")
    return _clean_text(slug) or None


class AlohatubeIE(InfoExtractor):
    IE_NAME = "Alohatube"
    _VALID_URL = r"https?://(?:www\.)?alohatube\.com/ktm/view\.cgi\?[^#]+"
    _TESTS = [
        {
            "url": (
                "https://www.alohatube.com/ktm/view.cgi?gid=240255123&u="
                "https://www.3movs.com/videos/469730/"
                "skinny-big-tits-hot-cute-teen-stepsister-fucked-in-the-"
                "shower/?site_id=002319"
            ),
            "info_dict": {
                "id": "240255123",
                "title": "skinny big tits hot cute teen stepsister fucked in "
                         "the shower",
            },
            "params": {"skip_download": True},
        },
    ]

    @classmethod
    def _match_id(cls, url):
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        gid = (query.get("gid") or [None])[0]
        if gid:
            return str(gid)
        return hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]

    def _resolve_redirect(self, url, video_id):
        response = self._request_webpage(
            Request(url, method="HEAD"), video_id,
            note="Resolving Alohatube outgoing link", fatal=False)
        if not response:
            return None
        try:
            final = response.url
        finally:
            response.close()
        if final and re.match(r"^https?://", final, re.I):
            return final
        return None

    def _real_extract(self, url):
        video_id = self._match_id(url)
        target = decode_target(url)
        if not target and needs_redirect_lookup(url):
            target = self._resolve_redirect(url, video_id)
        if not target:
            raise ExtractorError(
                "Could not decode the Alohatube outgoing link", expected=True)

        title = _title_from_url(target) or f"Video {video_id}"

        if MEDIA_EXT_RE.search(target):
            ext = determine_ext(target) or "mp4"
            return {
                "id": video_id,
                "title": title,
                "url": target,
                "ext": ext,
                "http_headers": {"Referer": url},
                "age_limit": 18,
                "webpage_url": url,
            }

        return self.url_result(
            target, video_title=title, video_id=video_id, ie_key=None)

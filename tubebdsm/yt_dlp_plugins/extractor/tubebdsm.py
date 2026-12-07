"""yt-dlp extractor plugin for Tube BDSM outgoing links.

tubebdsm.com is an aggregator: every card links to ``/out/?l=<token>`` and the
token is a base64-encoded CBOR/MessagePack blob containing the destination URL.
This plugin resolves the token and hands the destination to yt-dlp.  When the
destination is a direct media file it is returned as a normal format list.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/tubebdsm
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/tubebdsm/yt_dlp_plugins
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import html as _html
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["TubeBdsmIE"]

MEDIA_EXT_RE = re.compile(
    r"(?i)\.(?:mp4|m4v|webm|mov|mkv|flv|ts|m3u8)(?:$|\?)")


def _clean_text(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", _html.unescape(str(value))).strip() or None


def _decode_token(url):
    parsed = urllib.parse.urlsplit(url)
    query = urllib.parse.parse_qs(parsed.query)
    token = (query.get("l") or [None])[0]
    if not token:
        return None
    token = urllib.parse.unquote(token)
    token += "=" * (-len(token) % 4)
    try:
        data = base64.b64decode(token, validate=False)
    except (binascii.Error, ValueError):
        return None
    match = re.search(rb"https?://[\x21-\x7e]+", data)
    if not match:
        return None
    return match.group(0).decode("utf-8", "replace").rstrip("\\\"'<>")


def _title_from_url(url):
    path = urllib.parse.urlsplit(url).path
    slug = path.rstrip("/").rsplit("/", 1)[-1]
    slug = re.sub(r"(?i)\.(?:html?|php|aspx?|mp4|m3u8)$", "", slug)
    slug = re.sub(r"^\d+[-_]?", "", slug)
    slug = slug.replace("-", " ").replace("_", " ")
    return _clean_text(slug) or None


class TubeBdsmIE(InfoExtractor):
    IE_NAME = "TubeBDSM"
    _VALID_URL = r"https?://(?:www\.)?tubebdsm\.com/out/\?[^#]+"
    _TESTS = [
        {
            "url": (
                "https://www.tubebdsm.com/out/?l=3AASJ84ZzI0rq1RtMk5xRXZEWkR4"
                "AtluaHR0cHM6Ly9maGd0ZS5jb20vdmlkZW9zL05TRFQ2Sj91dG1fY2FtcGFp"
                "Z249cGJ3X2ZyZWUmdXRtX21lZGl1bT1yZWZlcnJhbCZ1dG1fc291cmNl"
                "PXBid2VizQMPonRjAc0Hiadwb3B1bGFyAdkweyJhbGwiOiIiLCJvcmllbnRh"
                "dGlvbiI6InN0cmFpZ2h0IiwicHJpY2luZyI6IiJ9wM5rFXfpwM4ABBy%2B"
                "qHN0ZXAgZGFk2T1beyIxIjoibUdpMXp6YjNwbngifSx7IjIiOiJtN1NoaENP"
                "ZUh1TiJ9LHsiMyI6IllRMkFNaG1YY2ZDIn1d&c=fcdf538e7ce1bd53&v=3"
            ),
            "info_dict": {
                "id": "6cc9a4f61e27a0f6",
                "title": "Stepdad Gets Rewarded for Hiding Easter Eggs",
            },
            "params": {"skip_download": True},
        },
    ]

    @classmethod
    def _match_id(cls, url):
        token = urllib.parse.parse_qs(
            urllib.parse.urlsplit(url).query).get("l", [""])[0]
        return hashlib.sha1(token.encode("utf-8")).hexdigest()[:16]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        target = _decode_token(url)
        if not target:
            raise ExtractorError(
                "Could not decode the Tube BDSM outgoing link", expected=True)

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
            target, video_title=title, video_id=video_id,
            ie_key=None)

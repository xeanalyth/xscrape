"""yt-dlp extractor for Qorno scene links.

Qorno does not host video files.  A scene link is always a tracking redirect::

    https://www.qorno.com/out/?l=<base64 payload>

The base64 payload contains the partner page URL as a length-prefixed UTF-8
string.  This extractor decodes that URL and returns a ``url_result`` so
yt-dlp can hand the partner page to its own extractors (or the generic
extractor).  It deliberately does not guess media URLs or download anything.
"""

from __future__ import annotations

import base64
import html
import re
import urllib.parse
from typing import Optional

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError


def decode_out_target(url: str) -> Optional[str]:
    """Return the partner URL encoded in a Qorno ``/out/`` link."""
    text = html.unescape(str(url or "").strip())
    parsed = urllib.parse.urlsplit(text)
    if parsed.path.rstrip("/") != "/out":
        return None
    encoded = (urllib.parse.parse_qs(parsed.query).get("l") or [""])[0]
    if not encoded:
        return None
    encoded = urllib.parse.unquote(encoded)
    padded = encoded + "=" * (-len(encoded) % 4)
    try:
        payload = base64.b64decode(padded, validate=False)
    except (ValueError, TypeError):
        return None
    match = re.search(rb"https?://[\x21-\x7e]+", payload)
    if not match:
        return None
    return match.group(0).decode("utf-8", "replace").rstrip(".,;")


class QornoIE(InfoExtractor):
    IE_NAME = "qorno"
    IE_DESC = "Qorno scene redirects (delegates to the partner extractor)"
    _VALID_URL = (
        r"https?://(?:www\.)?qorno\.com/out/"
        r"(?:\?[^#]*?\bl=(?P<id>[^&#]+)[^#]*)"
    )

    _TESTS = [
        {
            "url": (
                "https://www.qorno.com/out/?l=3AASPM4iDZS9q0lnQ045MUgwb1Jh"
                "AtlFaHR0cHM6Ly9hcm91bmQueHh4L3ZpZGVvcy8xMTU2NDgyL2JyYW5kaS1s"
                "b3ZlLWludGVycmFjaWFsLXBvcm4vP2FmZj0xMA%3D%3D"
            ),
            "info_dict": {
                "_type": "url",
                "url": (
                    "https://around.xxx/videos/1156482/"
                    "brandi-love-interracial-porn?aff=10"
                ),
            },
            "skip": "Redirect-only extractor; no media is hosted on Qorno.",
        }
    ]

    def _real_extract(self, url):
        target = decode_out_target(url)
        if not target:
            raise ExtractorError(
                "Could not decode the Qorno /out/ redirect payload",
                expected=True,
            )
        self.to_screen(f"Qorno redirects to {target}")
        return self.url_result(target)

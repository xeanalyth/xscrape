"""yt-dlp extractor plugin for worldphq.com.

WorldPHQ scene pages are query URLs, ``/?video=<id>&category=<name>``. They
embed a free HLS master playlist in the player markup. The site sits behind a
Cloudflare managed challenge that rejects the configured proxy's browser
fingerprint, so the page is requested with browser impersonation and, when the
proxied request is blocked, retried directly with ``curl_cffi``. Media
downloads keep the downloader's normal proxy settings.
"""

from __future__ import annotations

import html as _html
import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import DownloadError, ExtractorError, urljoin

__all__ = ["WorldPHQIE"]


def _clean_text(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", _html.unescape(str(value))).strip() or None


def _attr(tag, name):
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1",
        tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _hook_values(webpage):
    hook = re.search(
        r'<div\b[^>]*\bdata-a="v:s"[^>]*>', webpage or "", re.I | re.S)
    if not hook:
        return []
    key = re.search(
        r'\bdata-a-k=(?:"([^"]*)"|\'([^\']*)\')', hook.group(0), re.I | re.S)
    if not key:
        return []
    raw = _html.unescape(
        key.group(1) if key.group(1) is not None else key.group(2))
    try:
        values = json.loads(raw)
    except ValueError:
        return []
    if not isinstance(values, list):
        return []
    return [_clean_text(value) for value in values if _clean_text(value)]


class WorldPHQIE(InfoExtractor):
    IE_NAME = "worldphq"
    _VALID_URL = (
        r"https?://(?:www\.)?worldphq\.com/\?[^#\s]*\bvideo="
        r"(?P<id>[A-Za-z0-9]+)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.worldphq.com/"
                "?video=jozwkgN4bvz&category=hardcore"
            ),
            "info_dict": {
                "id": "jozwkgN4bvz",
                "title": "xxxteenworld - free teenie porn video 25",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]

    def _download_direct(self, url, video_id):
        """Fetch the page without the proxy, which Cloudflare rejects here."""
        try:
            from curl_cffi import requests as cffi_requests
        except ImportError as exc:
            raise ExtractorError(
                "curl_cffi is required to read worldphq.com; install it or "
                "retry from an egress Cloudflare does not challenge",
                expected=True) from exc
        session = cffi_requests.Session(trust_env=False)
        response = session.get(
            url, impersonate="chrome", timeout=30, allow_redirects=True)
        if response.status_code >= 400:
            raise ExtractorError(
                f"worldphq.com returned HTTP {response.status_code}",
                expected=True)
        return response.text

    def _real_extract(self, url):
        video_id = self._match_id(url)
        try:
            webpage = self._download_webpage(
                url, video_id, impersonate=True)
        except (ExtractorError, DownloadError):
            webpage = self._download_direct(url, video_id)

        title = _clean_text(
            self._html_search_regex(
                r"<title>(.*?)</title>", webpage, "title", default=None))
        hooks = _hook_values(webpage)
        if not title and hooks:
            title = hooks[-1]
        title = title or f"Video {video_id}"

        thumbnail = None
        for tag in re.findall(r"<video\b[^>]*>", webpage, re.I | re.S):
            poster = _attr(tag, "poster")
            if poster:
                if poster.startswith("//"):
                    poster = "https:" + poster
                thumbnail = urljoin(url, poster)
                break

        manifests = []
        for match in re.finditer(
                r"<source\b[^>]*\bsrc=[\"']([^\"']+\.m3u8[^\"']*)[\"']",
                webpage, re.I | re.S):
            manifest = urljoin(url, _html.unescape(match.group(1)))
            if manifest not in manifests:
                manifests.append(manifest)
        if not manifests:
            for match in re.finditer(
                    r"\bdata-video=[\"'](https?://[^\"']+\.m3u8[^\"']*)[\"']",
                    webpage, re.I | re.S):
                manifest = _html.unescape(match.group(1))
                if manifest not in manifests:
                    manifests.append(manifest)

        formats = []
        for manifest in manifests:
            formats.extend(self._extract_m3u8_formats(
                manifest, video_id, "mp4", m3u8_id="hls", fatal=False))
        if not formats:
            raise ExtractorError(
                "No HLS source found on the WorldPHQ scene page",
                expected=True)

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
        }
        if thumbnail:
            info["thumbnail"] = thumbnail
        if hooks:
            info["tags"] = hooks[:-1]
        return info

"""yt-dlp extractor plugin for justsextube.com.

JustSexTube scene pages are query URLs, ``/?video=<token>&c=<name>``.
Related-video links use ``/c/?...``, which redirects to the canonical scene
URL. The page embeds a free HLS master playlist in the Fluid Player markup.
The site sits behind a Cloudflare managed challenge that can reject the
configured proxy's browser fingerprint, so the page is requested with browser
impersonation and, when the proxied request is blocked, retried directly with
``curl_cffi``. Media downloads keep the downloader's normal proxy settings.
"""

from __future__ import annotations

import html as _html
import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import DownloadError, ExtractorError, urljoin

__all__ = ["JustSexTubeIE"]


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


def _canonical(webpage, fallback):
    for tag in re.findall(r"<link\b[^>]*>", webpage or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urljoin(fallback, href)
    return fallback


def _duration(webpage):
    match = re.search(
        r'fluid_fluid_control_duration"[^>]*>\s*[^<]*?/\s*([\d:]+)',
        webpage or "", re.I)
    if not match:
        match = re.search(r"\bknownDuration\s*:\s*(\d+)", webpage or "")
    if not match:
        return None
    text = match.group(1)
    if ":" in text:
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total or None
    return int(text) or None


class JustSexTubeIE(InfoExtractor):
    IE_NAME = "justsextube"
    _VALID_URL = (
        r"https?://(?:www\.)?justsextube\.com/(?:"
        r"\?(?:[^#\s]*&)?video=(?P<id>[A-Za-z0-9]+)"
        r"|c/\?(?:[^#\s]*&)?g=(?P<gid>[A-Za-z0-9]+)"
        r")"
    )
    _TESTS = [
        {
            "url": (
                "https://www.justsextube.com/"
                "?video=pYEQLRpJFzo&c=bisexual"
            ),
            "info_dict": {
                "id": "pYEQLRpJFzo",
                "title": (
                    "young amateur teen bisex threesome - boy stud girl"
                ),
                "age_limit": 18,
                "duration": 424,
            },
            "params": {"skip_download": True},
        },
        {
            "url": (
                "https://www.justsextube.com/"
                "c/?g=sFWd4V2cpJWPjZCeqlnQ3dXZJNEOx1zblRWa29zL"
                "&t=239042&i=104136036&c=bisexual"
            ),
            "only_matching": True,
        },
    ]

    def _download_direct(self, url, video_id):
        """Fetch the page without the proxy, which Cloudflare may reject."""
        try:
            from curl_cffi import requests as cffi_requests
        except ImportError as exc:
            raise ExtractorError(
                "curl_cffi is required to read justsextube.com; install it or "
                "retry from an egress Cloudflare does not challenge",
                expected=True) from exc
        session = cffi_requests.Session(trust_env=False)
        response = session.get(
            url, impersonate="chrome", timeout=30, allow_redirects=True)
        if response.status_code >= 400:
            raise ExtractorError(
                f"justsextube.com returned HTTP {response.status_code}",
                expected=True)
        return response.text

    def _real_extract(self, url):
        match = self._match_valid_url(url)
        video_id = match.group("id") or match.group("gid") or "scene"
        try:
            webpage = self._download_webpage(
                url, video_id, impersonate=True)
        except (ExtractorError, DownloadError):
            webpage = self._download_direct(url, video_id)

        title = _clean_text(
            self._html_search_regex(
                r"<h1\b[^>]*>(.*?)</h1>", webpage, "title", default=None))
        if not title:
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
        for found in re.finditer(
                r"<source\b[^>]*\bsrc=[\"']([^\"']+\.m3u8[^\"']*)[\"']",
                webpage, re.I | re.S):
            manifest = urljoin(url, _html.unescape(found.group(1)))
            if manifest not in manifests:
                manifests.append(manifest)
        if not manifests:
            for found in re.finditer(
                    r"\bdata-video=[\"'](https?://[^\"']+\.m3u8[^\"']*)[\"']",
                    webpage, re.I | re.S):
                manifest = _html.unescape(found.group(1))
                if manifest not in manifests:
                    manifests.append(manifest)

        formats = []
        for manifest in manifests:
            formats.extend(self._extract_m3u8_formats(
                manifest, video_id, "mp4", m3u8_id="hls", fatal=False))
        if not formats:
            raise ExtractorError(
                "No HLS source found on the JustSexTube scene page",
                expected=True)

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": _canonical(webpage, url),
        }
        if thumbnail:
            info["thumbnail"] = thumbnail
        duration = _duration(webpage)
        if duration:
            info["duration"] = duration
        if hooks:
            info["tags"] = hooks[:-1]
        return info

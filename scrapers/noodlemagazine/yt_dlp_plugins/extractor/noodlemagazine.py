"""yt-dlp extractor plugin for the Noodlemagazine mirror network.

Supports noodlemagazine.com, mat6tube.com, ukdevilz.com, tyler-brown.com,
exporntoons.net, actionviewphotography.com and their known subdomain/legacy
aliases.  Watch pages embed a playlist JSON object (``window.playlist`` on the
classic template, ``const p = {"globals": {"playlist": ...}}`` on the newer
actionviewphotography.com React layout) whose ``sources`` list holds signed
MP4 URLs for each quality on the pvvstream CDN.  The page is always fetched
first because those URLs expire quickly, and the page URL is sent as the
Referer.

Install from this folder:

    ./install.sh --no-stash

or point yt-dlp at the merged ``yt_dlp_plugins`` package.
"""

from __future__ import annotations

import html as _html
import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["NoodleMagazineIE"]


def _clean_text(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", _html.unescape(str(value))).strip() or None


def _attr(tag, name):
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1",
        tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _meta(webpage, prop):
    for tag in re.findall(r"<meta\b[^>]*>", webpage or "", re.I | re.S):
        key = (_attr(tag, "property") or _attr(tag, "name") or "").casefold()
        if key == prop.casefold():
            value = _attr(tag, "content")
            if value:
                return value
    return None


def _strip_tags(value):
    return _clean_text(re.sub(r"<[^>]+>", " ", value or ""))


def _page_title(webpage):
    match = re.search(
        r'<h1\b[^>]*>.*?<span\b[^>]*data-video-title-base\b[^>]*>(.*?)</span>',
        webpage or "", re.S | re.I)
    if match:
        title = _strip_tags(match.group(1))
        if title:
            return title
    match = re.search(
        r'<h1\b[^>]*class="[^"]*\bnm-watch-title\b[^"]*"[^>]*>(.*?)</h1>',
        webpage or "", re.S | re.I)
    if match:
        title = _strip_tags(match.group(1))
        if title:
            return title
    title = _clean_text(_meta(webpage, "og:title"))
    if title:
        return title
    raw = _strip_tags(re.search(
        r"<title\b[^>]*>(.*?)</title>", webpage or "", re.S | re.I).group(1)
        if re.search(r"<title\b[^>]*>(.*?)</title>", webpage or "", re.S | re.I)
        else "")
    return re.sub(r"(?i)\s+watch online\s*$", "", raw).strip() or None


def _decode_json_at(webpage, offset):
    try:
        data, _ = json.JSONDecoder().raw_decode(webpage[offset:].lstrip())
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _playlist(webpage):
    # Classic template: window.playlist = {...}
    match = re.search(r"window\.playlist\s*=\s*", webpage or "")
    if match:
        data = _decode_json_at(webpage, match.end())
        if data:
            return data
    # ActionView/Next.js template: const p = {..., "globals": {"playlist": ...}}
    match = re.search(r"\bconst\s+p\s*=\s*", webpage or "")
    if match:
        data = _decode_json_at(webpage, match.end())
        if data:
            globals_data = data.get("globals")
            if isinstance(globals_data, dict) and isinstance(
                    globals_data.get("playlist"), dict):
                return globals_data["playlist"]
            if isinstance(data.get("playlist"), dict):
                return data["playlist"]
            if isinstance(data.get("sources"), list):
                return data
    # Fallback for any page carrying an unescaped playlist key.
    for match in re.finditer(r'"playlist"\s*:\s*', webpage or ""):
        data = _decode_json_at(webpage, match.end())
        if data and isinstance(data.get("sources"), list):
            return data
    return {}


def _formats(webpage, webpage_url):
    formats = []
    seen = set()
    playlist = _playlist(webpage)
    sources = playlist.get("sources") if isinstance(playlist, dict) else None
    if not isinstance(sources, list):
        sources = []
    for source in sources:
        if not isinstance(source, dict):
            continue
        raw_url = source.get("file")
        if not isinstance(raw_url, str) or not raw_url.strip():
            continue
        format_url = urljoin(webpage_url, _html.unescape(raw_url.strip()))
        if not format_url.startswith(("http://", "https://")):
            continue
        if format_url in seen:
            continue
        seen.add(format_url)
        ext = determine_ext(format_url) or "mp4"
        label = str(source.get("label") or "").strip()
        height = int(label) if label.isdigit() else None
        if height is None:
            height_match = re.search(r"/videos/(\d{3,4})/", format_url)
            if height_match:
                height = int(height_match.group(1))
        entry = {
            "url": format_url,
            "ext": ext,
            "format_id": label or ext,
            "http_headers": {"Referer": webpage_url},
        }
        if height:
            entry["height"] = height
        if ext == "mp4":
            entry.setdefault("vcodec", "avc1")
            entry.setdefault("acodec", "mp4a")
        formats.append(entry)

    if not formats:
        fallback = _meta(webpage, "ya:ovs:content_url")
        if fallback:
            fallback_url = urljoin(webpage_url, fallback)
            formats.append({
                "url": fallback_url,
                "ext": determine_ext(fallback_url) or "mp4",
                "format_id": determine_ext(fallback_url) or "mp4",
                "http_headers": {"Referer": webpage_url},
            })
    return formats


class NoodleMagazineIE(InfoExtractor):
    IE_NAME = "noodlemagazine"
    _VALID_URL = (
        r"https?://(?:(?:www|adult|hot|18)\.)?"
        r"(?:noodlemagazine\.com|mat6tube\.com|ukdevilz\.com"
        r"|tyler-brown\.com|exporntoons\.net|actionviewphotography\.com"
        r"|waterdamagesandiego\.org)/watch/"
        r"(?P<id>-?\d+_\d+)(?:[/?#].*)?$"
    )
    _TESTS = [
        {
            "url": (
                "https://ukdevilz.com/watch/"
                "-192233167_456239022"
            ),
            "info_dict": {
                "id": "-192233167_456239022",
                "title": (
                    "Misconduct legal counsel blonde with big tits pleads her "
                    "case for deep anal [hardcore porn, with force, fucks the "
                    "slut in the ass, anal]"
                ),
                "age_limit": 18,
                "duration": 2428,
                "upload_date": "20200223",
            },
            "params": {"skip_download": True},
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        webpage_url = _meta(webpage, "og:url") or url

        title = _page_title(webpage) or f"Video {video_id}"
        thumbnail = _meta(webpage, "og:image")
        formats = _formats(webpage, webpage_url)
        if not formats:
            raise ExtractorError(
                "No downloadable MP4 source found", expected=True)

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": webpage_url,
        }
        if thumbnail:
            info["thumbnail"] = urljoin(webpage_url, thumbnail)

        duration = _meta(webpage, "video:duration")
        if duration and str(duration).strip().isdigit():
            info["duration"] = int(str(duration).strip())

        upload_date = _meta(webpage, "ya:ovs:upload_date")
        if upload_date:
            digits = re.sub(r"\D", "", upload_date)
            if len(digits) == 8:
                info["upload_date"] = digits
        return info

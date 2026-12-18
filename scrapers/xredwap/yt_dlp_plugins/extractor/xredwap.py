"""yt-dlp extractor plugin for xredwap.com.

xRedWap is a small mobile/WAP site.  Scene pages expose a plain HTML5 player
with one or more XVideos CDN MP4 sources under ``/xvid/video/<id>/<slug>``.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/xredwap
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/xredwap/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

try:
    from yt_dlp_plugins.extractor._xscrape_flaresolverr import (
        flaresolverr_post as _flaresolverr_post_shared,
    )
except ImportError:  # repo tests load plugins via spec_from_file_location
    import sys as _sys
    from pathlib import Path as _Path
    _shared_plugins = (
        _Path(__file__).resolve().parents[3]
        / "hqporner" / "yt_dlp_plugins" / "extractor"
    )
    if str(_shared_plugins) not in _sys.path:
        _sys.path.insert(0, str(_shared_plugins))
    from _xscrape_flaresolverr import (  # type: ignore[no-redef]
        flaresolverr_post as _flaresolverr_post_shared,
    )

__all__ = ["XRedWapIE"]

FLARESOLVERR_URL = (
    os.environ.get("XREDWAP_FLARESOLVERR_URL")
    or os.environ.get("FLARESOLVERR_URL")
    or "http://flaresolverr:8191/v1"
)
FLARESOLVERR_TIMEOUT = 60000


def _clean_text(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", _html.unescape(str(value))).strip() or None


def _attr(tag, name):
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1", tag or "",
        re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _solver_proxy_config(proxy):
    """Translate a proxy URL into a FlareSolverr ``proxy`` payload block."""
    text = str(proxy or "").strip()
    if not text:
        return None
    parts = urllib.parse.urlsplit(text)
    if not parts.hostname:
        return None
    scheme = (parts.scheme or "http").casefold()
    scheme = {"socks5h": "socks5", "socks4a": "socks4"}.get(scheme, scheme)
    host = parts.hostname
    if parts.port:
        host = "%s:%d" % (host, parts.port)
    config = {"url": "%s://%s" % (scheme, host)}
    if parts.username:
        config["username"] = urllib.parse.unquote(parts.username)
        config["password"] = urllib.parse.unquote(parts.password or "")
    return config


def _flaresolverr_page(url, proxy=None):
    """Return *url* through FlareSolverr, or None when it is unavailable.

    The solver's browser does not inherit yt-dlp's proxy, so it is forwarded in
    the payload; the solver API itself is called directly.
    """
    if not FLARESOLVERR_URL:
        return None
    payload = {
        "cmd": "request.get",
        "url": url,
        "maxTimeout": FLARESOLVERR_TIMEOUT,
    }
    solver_proxy = _solver_proxy_config(proxy)
    if solver_proxy:
        payload["proxy"] = solver_proxy
    data = _flaresolverr_post_shared(
        FLARESOLVERR_URL, payload, FLARESOLVERR_TIMEOUT / 1000 + 20)
    if not isinstance(data, dict):
        return None
    if str(data.get("status") or "").casefold() != "ok":
        return None
    solution = data.get("solution") or {}
    body = solution.get("response")
    return str(body) if body else None


class XRedWapIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?xredwap\.com/xvid/video/(?P<id>[^/?#]+)"
    )
    _TESTS = [
        {
            "url": (
                "https://xredwap.com/xvid/video/.akedvm702f/lesbian_2"
            ),
            "info_dict": {
                "id": ".akedvm702f",
                "title": "Lesbian 2",
                "ext": "mp4",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]

    def _solver_proxy(self):
        proxy = self.get_param("proxy")
        if proxy:
            return proxy
        for name in ("XREDWAP_PROXY", "HTTPS_PROXY", "https_proxy",
                     "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
            value = os.environ.get(name)
            if value and value.strip():
                return value.strip()
        return None

    def _real_extract(self, url):
        video_id = self._match_id(url)
        try:
            webpage = self._download_webpage(url, video_id)
        except Exception:
            webpage = _flaresolverr_page(url, self._solver_proxy())
            if not webpage:
                raise

        title = _clean_text(re.search(
            r"<div class='video_headline'[^>]*>(.*?)</div>",
            webpage, re.S | re.I).group(1)
            if re.search(r"<div class='video_headline'[^>]*>(.*?)</div>",
                         webpage, re.S | re.I) else None)
        if not title:
            title = self._html_extract_title(webpage, default=None)
        if not title:
            title = f"Video {video_id}"
        title = re.sub(r"\s*-\s*XRedWap\.CoM.*$", "", title, flags=re.I)

        sources = []
        for match in re.finditer(
                r"<(?:source|video)\b[^>]*\bsrc=[\"']([^\"']+)[\"']",
                webpage, re.I):
            sources.append(match.group(1))
        for match in re.finditer(
                r'<a\b[^>]*href=[\"\']([^\"\']+\.(?:mp4|m3u8)[^\"\']*)[\"\']',
                webpage, re.I):
            candidate = _html.unescape(match.group(1))
            if "xvideos-cdn.com" not in candidate and "/get_file/" not in candidate:
                continue
            sources.append(candidate)

        formats = []
        seen = set()
        for raw in sources:
            format_url = urljoin(url, _html.unescape(raw))
            if not format_url.startswith(("http://", "https://")):
                continue
            if format_url in seen:
                continue
            seen.add(format_url)
            ext = determine_ext(format_url)
            if ext == "unknown_video":
                ext = "mp4"
            path = urllib.parse.urlsplit(format_url).path
            if "/3gp/" in path:
                format_id = "3gp"
            elif "/mp4/" in path:
                format_id = "mp4"
            else:
                format_id = f"source-{len(formats) + 1}"
            formats.append({
                "url": format_url,
                "ext": ext,
                "format_id": format_id,
                "http_headers": {"Referer": url},
            })

        if not formats:
            raise ExtractorError(
                "No downloadable video sources found", expected=True)

        poster = _attr(
            re.search(r"(<video\b[^>]*>)", webpage, re.I).group(1)
            if re.search(r"(<video\b[^>]*>)", webpage, re.I) else "",
            "poster")
        if poster:
            poster = urljoin(url, poster)

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
        }
        if poster:
            info["thumbnail"] = poster
        return info

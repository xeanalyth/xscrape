"""yt-dlp extractor plugin for hqporner.com.

HQPorner is a gallery around a partner-hosted player.  The video page itself
only carries the iframe URL, for example::

    <iframe src="//mydaddy.cc/video/6602aa0b985afb40bb/"></iframe>

The partner page is a FluidPlayer setup with direct MP4 ``<source>`` tags, so
the plugin reads the page metadata from HQPorner and the formats (plus the
poster used for the thumbnail) from the partner player.

Some pages have no partner iframe; those are handled by looking for a direct
``<video>``/``<source>`` tag on the HQPorner page as a fallback.

Install from this folder::

    mkdir -p ~/.config/yt-dlp/plugins/hqporner
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/hqporner/yt_dlp_plugins
"""

from __future__ import annotations

import html
import json
import os
import re
import urllib.error
import urllib.request

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    extract_attributes,
    int_or_none,
    urljoin,
)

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

__all__ = ["HQPornerIE"]

FLARESOLVERR_URL = (
    os.environ.get("HQPORNER_FLARESOLVERR_URL")
    or os.environ.get("FLARESOLVERR_URL")
    or "http://flaresolverr:8191/v1"
)
FLARESOLVERR_TIMEOUT = 120000

_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


# A player iframe is usually mydaddy.cc, but keep the match host-agnostic so a
# partner change does not take the extractor down.  Ad iframes are excluded by
# host/path.
_IFRAME_RE = re.compile(
    r'<iframe\b[^>]*\bsrc=(["\'])(?P<src>[^"\']+)\1[^>]*>', re.IGNORECASE)
_IGNORED_IFRAME_HOSTS = (
    "adtng.com",
    "magsrv.com",
    "greentrafsa.com",
    "mavrtracktor.com",
    "zline0.com",
    "google",
    "doubleclick",
)
_SOURCE_RE = re.compile(r"<source\b[^>]*>", re.IGNORECASE)
_VIDEO_RE = re.compile(r"<video\b[^>]*>", re.IGNORECASE)
_MP4_RE = re.compile(
    r'(?:https?:)?//[^"\'\s<>]+?\.(?:mp4|m3u8)(?:\?[^"\'\s<>]*)?',
    re.IGNORECASE)


def _parse_duration(value):
    """Parse ``21m 48s``, ``1h 2m 3s`` and ``44:54`` into seconds."""
    text = str(value or "").strip()
    if not text:
        return None

    match = re.fullmatch(r"(?:(\d+)h\s*)?(?:(\d+)m\s*)?(?:(\d+)s)?", text)
    if match and any(match.groups()):
        hours, minutes, seconds = (int(part or 0) for part in match.groups())
        return hours * 3600 + minutes * 60 + seconds

    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total
    return None


def _absolute_url(value, base="https://hqporner.com/"):
    value = html.unescape(str(value or "")).strip()
    if not value:
        return None
    if value.startswith("//"):
        value = "https:" + value
    return urljoin(base, value)


def _format_height(label):
    match = re.search(r"(\d{3,4})p", str(label or ""), re.IGNORECASE)
    return int_or_none(match.group(1)) if match else None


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


class HQPornerIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.|m\.)?hqporner\.com/hdporn/"
        r"(?P<id>\d+)(?:-[^/?#]+)?\.html(?:[?#].*)?$"
    )
    _TESTS = [{
        "url": (
            "https://hqporner.com/hdporn/"
            "128837-entrance_to_her_ass_approved.html"
        ),
        "info_dict": {
            "id": "128837",
            "ext": "mp4",
            "title": "entrance to her ass approved",
            "duration": 1308,
            "age_limit": 18,
            "thumbnail": r"re:^https?://(?:[^/]+\.)?(?:bigcdn\.cc|mydaddy\.cc)/",
            "cast": ["Anissa Kate"],
            "tags": [
                "60fps", "anal", "big ass", "big tits", "brunette",
                "cumshot", "hairy",
            ],
        },
        "params": {"skip_download": True},
    }, {
        "url": (
            "https://m.hqporner.com/hdporn/"
            "128837-entrance_to_her_ass_approved.html"
        ),
        "only_matching": True,
    }]

    def _find_embed_url(self, webpage):
        for match in _IFRAME_RE.finditer(webpage):
            src = html.unescape(match.group("src")).strip()
            if not src or any(host in src for host in _IGNORED_IFRAME_HOSTS):
                continue
            if "mydaddy.cc/video/" in src or re.search(
                    r"/video/[^/?#]+/?", src):
                return _absolute_url(src)
        return None

    def _extract_formats(self, webpage, referer):
        formats = []
        seen = set()

        for tag in _SOURCE_RE.findall(webpage):
            attrs = extract_attributes(tag)
            url = _absolute_url(attrs.get("src"))
            if not url or url in seen:
                continue
            seen.add(url)

            label = (attrs.get("title") or attrs.get("label")
                     or attrs.get("res") or "")
            label = str(label).strip()
            height = _format_height(label)
            if not height and re.fullmatch(r"\d{3,4}", label):
                height = int(label)

            fmt = {
                "url": url,
                "format_id": label or f"format-{len(formats)}",
                "format_note": label or None,
                "http_headers": {"Referer": referer},
            }
            ext = determine_ext(url.split("?")[0])
            if ext:
                fmt["ext"] = ext
            else:
                fmt["ext"] = "mp4"
            if height:
                fmt["height"] = height
                fmt["preference"] = height
            formats.append(fmt)

        if not formats:
            for tag in _VIDEO_RE.findall(webpage):
                attrs = extract_attributes(tag)
                url = _absolute_url(attrs.get("src"))
                if url and url not in seen:
                    seen.add(url)
                    formats.append({
                        "url": url,
                        "format_id": f"format-{len(formats)}",
                        "ext": determine_ext(url.split("?")[0]) or "mp4",
                        "http_headers": {"Referer": referer},
                    })

        if not formats:
            for match in _MP4_RE.finditer(webpage):
                url = _absolute_url(match.group(0))
                if not url or url in seen:
                    continue
                seen.add(url)
                formats.append({
                    "url": url,
                    "format_id": f"format-{len(formats)}",
                    "ext": determine_ext(url.split("?")[0]) or "mp4",
                    "http_headers": {"Referer": referer},
                })

        return formats

    def _extract_title(self, webpage):
        for pattern in (
                r'<h1[^>]*class="[^"]*\bmain-h1\b[^"]*"[^>]*>(.*?)</h1>',
                r'<h1[^>]*style="[^"]*font-size\s*:\s*18px[^"]*"[^>]*>(.*?)</h1>'):
            title = self._html_search_regex(
                pattern, webpage, "title", default=None, flags=re.S)
            if title:
                return self._clean_title(title)

        title = self._html_extract_title(webpage, default=None)
        if title:
            return self._clean_title(
                re.sub(r"\s*-\s*HQporner\.com\s*$", "", title,
                       flags=re.IGNORECASE))
        return None

    @staticmethod
    def _clean_title(value):
        return html.unescape(re.sub(r"<[^>]+>", " ", value or "")).strip()

    def _extract_list(self, webpage, pattern):
        names = []
        for match in re.finditer(pattern, webpage, re.IGNORECASE | re.S):
            name = html.unescape(
                re.sub(r"<[^>]+>", "", match.group(1))).strip()
            if name and name not in names:
                names.append(name)
        return names

    def _solver_proxy(self):
        proxy = self.get_param("proxy")
        if proxy:
            return proxy
        for name in ("HQPORNER_PROXY", "HTTPS_PROXY", "https_proxy",
                     "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
            value = os.environ.get(name)
            if value and value.strip():
                return value.strip()
        return None

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group("id")

        try:
            webpage = self._download_webpage(
                url, video_id, note="Downloading video page",
                headers={"User-Agent": _USER_AGENT})
        except Exception:
            webpage = _flaresolverr_page(url, self._solver_proxy())
            if not webpage:
                raise

        title = self._extract_title(webpage)
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        embed_url = self._find_embed_url(webpage)
        formats = []
        thumbnail = None
        if embed_url:
            player_page = self._download_webpage(
                embed_url, video_id, note="Downloading partner player",
                headers={
                    "User-Agent": _USER_AGENT,
                    "Referer": url,
                })
            # The partner page builds its <video>/<source> tags inside a JS
            # string, so the quotes arrive backslash-escaped.
            player_page = re.sub(r"\\([\"'/])", r"\1", player_page)
            formats = self._extract_formats(player_page, embed_url)
            poster = self._html_search_regex(
                r'<video\b[^>]*\bposter=(["\'])(?P<url>[^"\']+)\1',
                player_page, "poster", default=None, group="url")
            if poster:
                thumbnail = _absolute_url(poster, embed_url)

        if not formats:
            formats = self._extract_formats(webpage, url)
        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True)

        if not thumbnail:
            poster = self._html_search_regex(
                r'<video\b[^>]*\bposter=(["\'])(?P<url>[^"\']+)\1',
                webpage, "poster", default=None, group="url")
            if poster:
                thumbnail = _absolute_url(poster)

        duration_text = self._html_search_regex(
            r'class="[^"]*\bfa-clock-o\b[^"]*"[^>]*>\s*([^<]+)',
            webpage, "duration", default=None)
        if not duration_text:
            duration_text = self._html_search_regex(
                r'class="[^"]*\bmeta_data\b[^"]*"[^>]*>\s*'
                r'(\d+[hm]\s*\d+s?)',
                webpage, "duration", default=None)

        description = self._html_search_meta(
            ("description", "og:description"), webpage, default=None)

        cast = self._extract_list(
            webpage, r'<a[^>]+href="/actress/[^"]+"[^>]*>(.*?)</a>')
        tags = self._extract_list(
            webpage, r'<a[^>]+href="/category/[^"]+"[^>]*>(.*?)</a>')

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
            "thumbnail": thumbnail,
            "description": description,
            "duration": _parse_duration(duration_text),
        }
        if cast:
            info["cast"] = cast
        if tags:
            info["tags"] = tags
        return info

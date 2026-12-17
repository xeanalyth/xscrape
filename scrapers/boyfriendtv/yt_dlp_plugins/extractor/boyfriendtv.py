"""yt-dlp extractor plugin for BoyFriendTV.

BoyFriendTV (boyfriend.tv, boyfriendtv.in, boyfriendtv.com and the mirror
domains) serves free MP4/HLS media from a signed ``<source>``/``sources``
player. Scene pages also carry a
schema.org ``VideoObject`` block with the title, tags, thumbnail, duration and
upload date.

The site age-gates Australian and some other egresses. Use ``--cookies`` with a
verified browser session when the page shows ``Age Verification is required``.
When the direct request is blocked the extractor retries through FlareSolverr
(``BOYFRIENDTV_FLARESOLVERR_URL`` or ``FLARESOLVERR_URL``, default
``http://flaresolverr:8191/v1``), forwarding yt-dlp's proxy to the solver.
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
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    urljoin,
)

__all__ = ["BoyFriendTVIE"]

FLARESOLVERR_URL = (
    os.environ.get("BOYFRIENDTV_FLARESOLVERR_URL")
    or os.environ.get("FLARESOLVERR_URL")
    or "http://flaresolverr:8191/v1"
)
def _timeout_ms(name, default):
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        value = int(float(raw))
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


FLARESOLVERR_TIMEOUT = _timeout_ms(
    "BOYFRIENDTV_FLARESOLVERR_TIMEOUT_MS", 120000)
FLARESOLVERR_SESSION = (
    os.environ.get("BOYFRIENDTV_FLARESOLVERR_SESSION") or "boyfriendtv-ytdlp")


def _solver_proxy_config(proxy):
    if not proxy:
        return None
    parts = urllib.parse.urlsplit(proxy)
    if not parts.hostname:
        return None
    host = parts.hostname
    if parts.port:
        host = f"{host}:{parts.port}"
    config = {"url": f"{parts.scheme or 'http'}://{host}"}
    if parts.username:
        config["username"] = urllib.parse.unquote(parts.username)
        config["password"] = urllib.parse.unquote(parts.password or "")
    return config


def _flaresolverr_payload(url, proxy):
    payload = {
        "cmd": "request.get",
        "url": url,
        "maxTimeout": FLARESOLVERR_TIMEOUT,
    }
    solver_proxy = _solver_proxy_config(proxy)
    if solver_proxy:
        payload["proxy"] = solver_proxy
    if FLARESOLVERR_SESSION:
        payload["session"] = FLARESOLVERR_SESSION
    return payload


def _flaresolverr_post(payload, timeout):
    request = urllib.request.Request(
        FLARESOLVERR_URL, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    # FlareSolverr is a local service; do not route it through yt-dlp's proxy.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            data = json.load(exc)
        except (OSError, ValueError):
            return None
    except (OSError, ValueError, urllib.error.URLError):
        return None
    return data if isinstance(data, dict) else None


def _flaresolverr_session(proxy=None, recreate=False):
    session = FLARESOLVERR_SESSION
    if not session or not FLARESOLVERR_URL:
        return None
    if recreate:
        _flaresolverr_post(
            {"cmd": "sessions.destroy", "session": session}, timeout=15)
    else:
        # Stash and the downloader use separate named sessions so a concurrent
        # scrape cannot navigate the same browser tab under the other request.
        # Reuse the live one when present and create only when it is missing.
        status = _flaresolverr_post({"cmd": "sessions.list"}, timeout=10)
        if (status and str(status.get("status") or "").casefold() == "ok"
                and session in (status.get("sessions") or [])):
            return session
    create = {"cmd": "sessions.create", "session": session}
    solver_proxy = _solver_proxy_config(proxy)
    if solver_proxy:
        create["proxy"] = solver_proxy
    data = _flaresolverr_post(create, timeout=15)
    if not data or str(data.get("status") or "").casefold() != "ok":
        # A concurrent request may have created the named session first.
        status = _flaresolverr_post({"cmd": "sessions.list"}, timeout=10)
        if (status and str(status.get("status") or "").casefold() == "ok"
                and session in (status.get("sessions") or [])):
            return session
        return None
    return session


def _session_failed(data):
    """Return True when FlareSolverr reports a broken browser/session."""
    if not isinstance(data, dict):
        return False
    if str(data.get("status") or "").casefold() == "ok":
        return False
    message = str(data.get("message") or "").casefold()
    return any(token in message for token in (
        "invalid session id", "session deleted", "session not found",
        "session invalid", "browser has closed", "tab crashed",
        "cannot connect to chrome", "chrome not reachable",
        "unable to receive message from renderer", "disconnected",
        "connection refused", "no such session",
    ))


def _flaresolverr_page(url, proxy=None):
    """Return *url* through FlareSolverr, or None when it is unavailable."""
    if not FLARESOLVERR_URL:
        return None
    session = _flaresolverr_session(proxy)
    payload = _flaresolverr_payload(url, proxy)
    if session:
        payload["session"] = session
    else:
        payload.pop("session", None)
    data = _flaresolverr_post(payload, timeout=FLARESOLVERR_TIMEOUT / 1000 + 20)
    if _session_failed(data) and session:
        session = _flaresolverr_session(proxy, recreate=True)
        if session:
            payload["session"] = session
            data = _flaresolverr_post(
                payload, timeout=FLARESOLVERR_TIMEOUT / 1000 + 20)
    if not data or str(data.get("status") or "").casefold() != "ok":
        return None
    solution = data.get("solution") or {}
    body = solution.get("response")
    return str(body) if body else None


def _looks_blocked(webpage):
    return (
        "Age Verification is required" in webpage
        or "Just a moment..." in webpage
        or "cf-chl-" in webpage
    )


def _clean(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", _html.unescape(str(value))).strip() or None


def _parse_duration(value):
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return int(value) or None
    text = str(value).strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    match = re.match(
        r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$",
        text, re.I)
    if match:
        days, hours, minutes, seconds = match.groups()
        total = (int(days or 0) * 86400 + int(hours or 0) * 3600
                 + int(minutes or 0) * 60 + float(seconds or 0))
        return int(total) or None
    if ":" in text:
        try:
            total = 0
            for part in text.split(":"):
                total = total * 60 + int(part)
            return total or None
        except ValueError:
            return None
    return None


def _upload_date(value):
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})",
                      str(value or ""))
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}{int(month):02d}{int(day):02d}"


def _ld_video(webpage):
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>", webpage or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip())
        except (ValueError, TypeError):
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            if str(item.get("@type", "")).casefold() == "videoobject":
                return item
            graph = item.get("@graph")
            if isinstance(graph, list):
                for entry in graph:
                    if (isinstance(entry, dict)
                            and str(entry.get("@type", "")).casefold()
                            == "videoobject"):
                        return entry
    return {}


def _sources(webpage):
    raw_sources = []
    for raw in re.findall(
            r"var\s+sources\s*=\s*(\[.*?\]);", webpage or "", re.S | re.I):
        try:
            parsed = json.loads(_html.unescape(raw))
        except (ValueError, TypeError):
            continue
        if isinstance(parsed, list):
            raw_sources.extend(item for item in parsed if isinstance(item, dict))
    for raw in re.findall(
            r"\bsources\s*:\s*(\{[^{}]*\})", webpage or "", re.S | re.I):
        try:
            parsed = json.loads(_html.unescape(raw))
        except (ValueError, TypeError):
            continue
        if isinstance(parsed, dict):
            for key, value in parsed.items():
                if not isinstance(value, str) or not value.strip():
                    continue
                raw_sources.append({
                    "src": value.strip(),
                    "desc": str(key),
                    "hls": "hls" in str(key).casefold(),
                })
    for match in re.finditer(
            r'<source\b[^>]*\bsrc="([^"]+)"[^>]*>', webpage or "", re.I):
        raw_sources.append({"src": _html.unescape(match.group(1)),
                            "desc": "mp4", "hls": False})
    multi = re.search(
        r"var\s+multiSource\s*=\s*['\"]([^'\"]+)['\"]", webpage or "", re.I)
    if multi:
        raw_sources.append({"src": _html.unescape(multi.group(1)),
                            "desc": "auto", "hls": True})
    return raw_sources


class BoyFriendTVIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?(?:boyfriend\.tv"
        r"|boyfriendtv\.(?:in|com|net|org|fun|im|xyz|xxx|info|me|ws)"
        r"|boyfriendtv3\.com|bftv\.(?:tv|gay)"
        r"|boyfriendfans\.com|boyfriendstar\.com|boyfriendfan\.com)"
        r"/(?:videos|embed)/(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.boyfriendtv.in/videos/814614/"
                "white-bull-destroys-black-boy-hole/"
            ),
            "info_dict": {
                "id": "814614",
                "ext": "mp4",
                "age_limit": 18,
            },
            "skip": "age verification / Cloudflare from this egress",
        },
    ]

    def _solver_proxy(self):
        proxy = self.get_param("proxy")
        if proxy:
            return proxy
        for name in ("BOYFRIENDTV_PROXY", "HTTPS_PROXY", "https_proxy",
                     "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
            value = os.environ.get(name)
            if value and value.strip():
                return value.strip()
        return None

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = None
        error = None
        try:
            webpage = self._download_webpage(url, video_id)
        except Exception as exc:  # noqa: BLE001 - retried through FlareSolverr
            error = exc
        if webpage is None or _looks_blocked(webpage):
            solved = _flaresolverr_page(url, self._solver_proxy())
            if solved is not None:
                webpage = solved
        if webpage is None:
            if error is not None:
                raise error
            raise ExtractorError("Unable to download the scene page",
                                 expected=True)
        if "Age Verification is required" in webpage:
            raise ExtractorError(
                "Age verification required. Use --cookies with a verified "
                "browser session or a non-gated proxy.", expected=True)
        if "Just a moment..." in webpage or "cf-chl-" in webpage:
            raise ExtractorError(
                "Cloudflare challenge. Use --cookies with cf_clearance or a "
                "residential proxy.", expected=True)

        video = _ld_video(webpage)
        title = (_clean(video.get("name"))
                 or self._og_search_title(webpage, default=None)
                 or self._html_search_regex(
                     r"<h1[^>]*>(.*?)</h1>", webpage, "title", default=None))
        if not title:
            raise ExtractorError("Scene page has no title", expected=True)

        webpage_url = video.get("mainEntityOfPage") or url
        if isinstance(webpage_url, dict):
            webpage_url = webpage_url.get("@id") or webpage_url.get("url") or url
        webpage_url = urljoin(url, str(webpage_url))

        formats = []
        seen = set()
        for source in _sources(webpage):
            src = _clean(source.get("src"))
            if not src:
                continue
            format_url = urljoin(webpage_url, src)
            if format_url in seen:
                continue
            seen.add(format_url)
            is_hls = bool(source.get("hls")) or determine_ext(
                format_url) == "m3u8"
            quality = _clean(source.get("desc")) or "auto"
            fmt = {
                "url": format_url,
                "format_id": ("hls-" if is_hls else "mp4-") + quality,
                "http_headers": {"Referer": webpage_url},
            }
            if is_hls:
                fmt["ext"] = "mp4"
                fmt["protocol"] = "m3u8_native"
            else:
                fmt["ext"] = "mp4"
            formats.append(fmt)
        if not formats:
            raise ExtractorError(
                "No downloadable video files found on the page", expected=True)

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": webpage_url,
        }
        thumbnail = video.get("thumbnailUrl")
        if isinstance(thumbnail, list):
            thumbnail = thumbnail[0] if thumbnail else None
        if thumbnail:
            info["thumbnail"] = urljoin(webpage_url, thumbnail)
        duration = _parse_duration(video.get("duration"))
        if duration:
            info["duration"] = duration
        upload_date = _upload_date(video.get("uploadDate"))
        if upload_date:
            info["upload_date"] = upload_date
        description = _clean(video.get("description"))
        if description:
            info["description"] = description
        tags = video.get("keywords")
        if isinstance(tags, str):
            tags = [tag.strip() for tag in tags.split(",") if tag.strip()]
        if tags:
            info["tags"] = tags
        actors = video.get("actor")
        if isinstance(actors, dict):
            actors = [actors]
        if isinstance(actors, list):
            cast = [_clean(actor.get("name")) for actor in actors
                    if isinstance(actor, dict)]
            cast = [name for name in cast if name]
            if cast:
                info["cast"] = cast
        return info

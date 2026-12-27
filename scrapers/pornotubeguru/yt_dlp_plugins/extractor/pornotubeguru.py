"""yt-dlp extractor plugin for pornotubeguru.com.

PornoTubeguru scene pages are query URLs, ``/?v=<token>&c=<name>``.
Related-video links use ``/c/?...``, which redirects to the canonical scene
URL.  The page embeds a free HLS master playlist in the Fluid Player markup.
The site sits behind a Cloudflare managed challenge, so the page is requested
with browser impersonation and curled directly when the proxy is challenged;
when that still does not clear, the configured FlareSolverr/Byparr endpoint is
used.  Media downloads keep the downloader's normal proxy settings.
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
from yt_dlp.utils import DownloadError, ExtractorError, urljoin

__all__ = ["PornoTubeguruIE"]

DEFAULT_TIMEOUT_MS = 120000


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


def _visible_tags(webpage):
    block = re.search(
        r'<div\b[^>]*\bclass=["\']riq["\'][^>]*>(.*?)</div>',
        webpage or "", re.I | re.S)
    if not block:
        return []
    return [
        _clean_text(name)
        for name in re.findall(r"<a\b[^>]*>(.*?)</a>", block.group(1),
                               re.S | re.I)
        if _clean_text(name)
    ]


def _category(url, webpage=None):
    query = urllib.parse.parse_qs(
        urllib.parse.urlsplit(str(url or "")).query)
    for value in query.get("c") or []:
        text = _clean_text(value)
        if text:
            return text
    hooks = _hook_values(webpage) if webpage else []
    return hooks[0] if hooks else None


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


def _looks_like_challenge(text):
    head = (text or "")[:30000]
    return bool(
        "cf-chl-" in head
        or "challenges.cloudflare.com" in head
        or "Just a moment..." in head
        or re.search(
            r"(?is)<title>\s*(?:just a moment|attention required|access denied)",
            head)
    )


def _env_value(name):
    value = os.environ.get(name)
    return value.strip() if value and value.strip() else None


def _solver_endpoint():
    explicit = (
        _env_value("PORNOTUBEGURU_FLARESOLVERR_URL")
        or _env_value("FLARESOLVERR_URL"))
    if explicit:
        return explicit
    if (_env_value("USE_SOLVER") or "").casefold() == "byparr":
        return "http://byparr:8191/v1"
    return "http://flaresolverr:8191/v1"


def _proxy_parts(proxy):
    parts = urllib.parse.urlsplit(str(proxy or "").strip())
    if not parts.hostname:
        return None
    scheme = (parts.scheme or "http").casefold()
    if scheme == "socks5h":
        scheme = "socks5"
    elif scheme == "socks4a":
        scheme = "socks4"
    host = parts.hostname
    if parts.port:
        host = "%s:%d" % (host, parts.port)
    return {
        "url": "%s://%s" % (scheme, host),
        "username": urllib.parse.unquote(parts.username or ""),
        "password": urllib.parse.unquote(parts.password or ""),
    }


def _solver_page(url, proxy=None):
    endpoint = _solver_endpoint()
    if not endpoint:
        return None
    try:
        timeout_ms = int(float(
            _env_value("PORNOTUBEGURU_FLARESOLVERR_TIMEOUT_MS")
            or DEFAULT_TIMEOUT_MS))
    except (TypeError, ValueError):
        timeout_ms = DEFAULT_TIMEOUT_MS
    payload = {
        "cmd": "request.get",
        "url": url,
        "maxTimeout": timeout_ms,
    }
    headers = {"Content-Type": "application/json"}
    kind = (_env_value("USE_SOLVER") or "").casefold()
    if kind == "byparr":
        config = _proxy_parts(proxy)
        if config:
            headers["X-Proxy-Server"] = config["url"]
            if config["username"]:
                headers["X-Proxy-Username"] = config["username"]
            if config["password"]:
                headers["X-Proxy-Password"] = config["password"]
    elif proxy:
        config = _proxy_parts(proxy)
        if config:
            payload["proxy"] = config
    request = urllib.request.Request(
        endpoint, data=json.dumps(payload).encode("utf-8"), headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout_ms / 1000 + 20) as response:
            data = json.load(response)
    except (OSError, ValueError, urllib.error.URLError):
        return None
    if not isinstance(data, dict):
        return None
    if str(data.get("status") or "").casefold() != "ok":
        return None
    solution = data.get("solution") or {}
    body = solution.get("response")
    return str(body) if body else None


class PornoTubeguruIE(InfoExtractor):
    IE_NAME = "pornotubeguru"
    _VALID_URL = (
        r"https?://(?:www\.)?pornotubeguru\.com/(?:"
        r"\?(?:[^#\s]*&)?v=(?P<id>[A-Za-z0-9]+)"
        r"|c/\?(?:[^#\s]*&)?g=(?P<gid>[^&\s#]+)"
        r")"
    )
    _TESTS = [
        {
            "url": (
                "https://www.pornotubeguru.com/"
                "?v=OxNG97jD7Ns&c=bisexual"
            ),
            "info_dict": {
                "id": "OxNG97jD7Ns",
                "title": (
                    "young amateur teenage bisex threesome - boy boy girl"
                ),
                "age_limit": 18,
                "duration": 424,
            },
            "params": {"skip_download": True},
        },
        {
            "url": (
                "https://www.pornotubeguru.com/"
                "c/?g=example&t=25800&i=40231200&c=bisexual"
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
                "curl_cffi is required to read pornotubeguru.com; install it or "
                "retry through the configured solver",
                expected=True) from exc
        session = cffi_requests.Session(trust_env=False)
        response = session.get(
            url, impersonate="chrome", timeout=30, allow_redirects=True)
        if response.status_code >= 400:
            raise ExtractorError(
                f"pornotubeguru.com returned HTTP {response.status_code}",
                expected=True)
        return response.text

    def _solver_proxy(self):
        proxy = self.get_param("proxy")
        if proxy:
            return proxy
        for name in ("PORNOTUBEGURU_PROXY", "HTTPS_PROXY", "https_proxy",
                     "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
            value = _env_value(name)
            if value:
                return value
        return None

    def _real_extract(self, url):
        match = self._match_valid_url(url)
        video_id = match.group("id") or match.group("gid") or "scene"
        webpage = None
        try:
            webpage = self._download_webpage(
                url, video_id, impersonate=True)
        except (ExtractorError, DownloadError):
            webpage = None
        if not webpage or _looks_like_challenge(webpage):
            try:
                direct = self._download_direct(url, video_id)
            except (ExtractorError, DownloadError):
                direct = None
            if direct and not _looks_like_challenge(direct):
                webpage = direct
        if not webpage or _looks_like_challenge(webpage):
            solved = _solver_page(url, self._solver_proxy())
            if solved:
                webpage = solved
        if not webpage:
            raise ExtractorError(
                "Unable to download the PornoTubeguru scene page",
                expected=True)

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
                "No HLS source found on the PornoTubeguru scene page",
                expected=True)

        canonical = _canonical(webpage, url)
        tags = _visible_tags(webpage)
        category = _category(canonical, webpage) or _category(url, webpage)
        if tags and category and tags[0].casefold() == category.casefold():
            tags = tags[1:]
        if not tags and hooks:
            tags = hooks[:-1]
            if tags and category and tags[0].casefold() == category.casefold():
                tags = tags[1:]
        if category:
            tags = [category] + tags

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": canonical,
        }
        if thumbnail:
            info["thumbnail"] = thumbnail
        duration = _duration(webpage)
        if duration:
            info["duration"] = duration
        if tags:
            info["tags"] = tags
        return info

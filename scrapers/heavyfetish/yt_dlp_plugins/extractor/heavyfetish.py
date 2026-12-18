"""yt-dlp extractor plugin for heavyfetish.com.

HeavyFetish is a KVS fetish tube behind BunnyShield. The watch page embeds a
standard KVS ``flashvars`` object with the 480p, 720p and 1080p progressive
MP4 URLs; the embed page exposes the same object. The site also publishes
Open Graph metadata and a details block with title, release date, duration,
poster, categories, tags and models.

A direct request can receive the BunnyShield proof-of-work challenge. When
yt-dlp's normal downloader is challenged the extractor retries with
``curl_cffi`` Chrome TLS impersonation and the proxy configured in the
environment (``HEAVYFETISH_PROXY``, ``HTTPS_PROXY`` or ``ALL_PROXY``, or the
yt-dlp ``--proxy`` option). ``socks5://`` is normalised to ``socks5h://``.
If curl_cffi is not installed, the extractor raises a clear error instead of
trying to solve the challenge.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/heavyfetish
    ln -s "$PWD/yt_dlp_plugins" \
        ~/.config/yt-dlp/plugins/heavyfetish/yt_dlp_plugins
"""

from __future__ import annotations

import datetime
import html
import os
import re
from typing import Any, Dict, List, Optional

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    parse_duration,
    urljoin,
)

__all__ = ["HeavyFetishIE"]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
_BASE = "https://heavyfetish.com/"
_IMPERSONATE = os.environ.get("HEAVYFETISH_IMPERSONATE", "chrome")
_PROXY_ENV_VARS = (
    "HEAVYFETISH_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
_CURL_CFFI_ERROR = (
    "HeavyFetish is behind BunnyShield. Install curl_cffi in the Python "
    "running yt-dlp (pip install curl_cffi) and point HEAVYFETISH_PROXY, "
    "HTTPS_PROXY or ALL_PROXY at a working proxy; socks5:// is normalised "
    "to socks5h://."
)
_CHALLENGE_ERROR = (
    "HeavyFetish returned its BunnyShield proof-of-work challenge instead of "
    "the video page. Route yt-dlp through a proxy (HEAVYFETISH_PROXY, "
    "HTTPS_PROXY or ALL_PROXY) and ensure curl_cffi is installed."
)
_EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")


def _normalize_proxy(value: Any) -> str:
    text = str(value or "").strip()
    if text.casefold().startswith("socks5://"):
        return "socks5h://" + text[len("socks5://"):]
    if text.casefold().startswith("socks4://"):
        return "socks4a://" + text[len("socks4://"):]
    return text


def _proxy() -> Optional[str]:
    for name in _PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return _normalize_proxy(value.strip())
    return None


def _looks_like_challenge(text: str) -> bool:
    head = (text or "")[:30000]
    return bool(
        "data-pow=" in head
        or "Establishing a secure connection" in head
        or "shield-challenge.js" in head
        or "bunny-shield/assets" in head
        or re.search(
            r"(?is)<title>\s*(?:just a moment|attention required|access denied)",
            head,
        )
    )


def _clean(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    text = html.unescape(text)
    return " ".join(text.split()).strip()


def _clean_title(value: Any) -> str:
    text = _clean(value)
    text = _EXTENSION_RE.sub("", text)
    text = re.sub(
        r"\s*(?:[|/]\s*Heavy\s*Fetish(?:\.com)?\s*$|"
        r"-\s*Heavy\s*Fetish(?:\.com)?\s*$)",
        "",
        text,
        flags=re.I,
    )
    return text.strip(" -|:")


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        r'(?<![\w-])%s\s*=\s*(["\'])(.*?)\1' % re.escape(name),
        tag or "",
        re.S | re.I,
    )
    return html.unescape(match.group(2)).strip() if match else None


def _meta(markup: str, name: str) -> Optional[str]:
    wanted = name.casefold()
    for tag in re.findall(r"<meta\b[^>]*>", markup or "", re.I):
        key = (_attr(tag, "property") or _attr(tag, "name") or "").casefold()
        if key == wanted:
            value = _attr(tag, "content")
            if value:
                return value
    return None


def _canonical_url(markup: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", markup or "", re.I):
        rel = (_attr(tag, "rel") or "").casefold()
        if "canonical" in rel.split():
            href = _attr(tag, "href")
            if href:
                return urljoin(fallback, href)
    og_url = _meta(markup, "og:url")
    if og_url:
        return urljoin(fallback, og_url)
    return fallback


def _js_unescape(value: str) -> str:
    def replace(match):
        code = match.group(1)
        mapping = {
            "n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f",
            "v": "\v", "0": "\0", "\\": "\\", "'": "'", '"': '"', "/": "/",
        }
        if code in mapping:
            return mapping[code]
        if code.startswith("u") and len(code) == 5:
            try:
                return chr(int(code[1:], 16))
            except ValueError:
                return code
        if code.startswith("x") and len(code) == 3:
            try:
                return chr(int(code[1:], 16))
            except ValueError:
                return code
        return code

    return re.sub(r"\\(u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|.)", replace, value)


def _extract_balanced(text: str, start: int) -> Optional[str]:
    depth = 0
    index = start
    while index < len(text):
        char = text[index]
        if char in "\"'":
            quote = char
            index += 1
            while index < len(text):
                if text[index] == "\\":
                    index += 2
                    continue
                if text[index] == quote:
                    index += 1
                    break
                index += 1
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
        index += 1
    return None


def _parse_flashvars(block: str) -> Dict[str, Any]:
    data: Dict[str, Any] = {}
    pattern = re.compile(
        r"""(?P<key>[A-Za-z_$][\w$]*)\s*:\s*"""
        r"""(?P<value>'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|"""
        r"""true|false|null|-?\d+(?:\.\d+)?)""",
        re.S,
    )
    for match in pattern.finditer(block):
        key = match.group("key")
        raw = match.group("value")
        if raw.startswith(("'", '"')):
            data[key] = _js_unescape(raw[1:-1])
        elif raw == "true":
            data[key] = True
        elif raw == "false":
            data[key] = False
        elif raw == "null":
            data[key] = None
        else:
            try:
                data[key] = int(raw)
            except ValueError:
                data[key] = float(raw)
    return data


def _find_flashvars(markup: str) -> Dict[str, Any]:
    match = re.search(r"\bvideo_id\s*:\s*['\"]?\d+", markup or "")
    if not match:
        return {}
    start = markup.rfind("{", 0, match.start())
    if start < 0:
        return {}
    block = _extract_balanced(markup, start)
    return _parse_flashvars(block) if block else {}


def _height(value: Any) -> Optional[int]:
    text = str(value or "")
    match = re.search(r"(?<!\d)(\d{3,4})\s*p\b", text, re.I)
    if match:
        return int(match.group(1))
    match = re.fullmatch(r"\s*(\d{3,4})\s*", text)
    return int(match.group(1)) if match else None


def _parse_date(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", text)
    if not match:
        match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if not match:
        return None
    year, month, day = (int(part) for part in match.groups())
    try:
        return datetime.date(year, month, day).strftime("%Y%m%d")
    except ValueError:
        return None


def _duration_from_meta(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    return parse_duration(text)


def _scene_duration(markup: str, flashvars: Dict[str, Any]) -> Optional[int]:
    for candidate in (
        _meta(markup, "video:duration"),
        flashvars.get("video_duration"),
        flashvars.get("duration"),
    ):
        duration = _duration_from_meta(candidate)
        if duration:
            return duration
    match = re.search(r"Duration:\s*<em>(.*?)</em>", markup or "",
                      re.S | re.I)
    if match:
        return parse_duration(_clean(match.group(1)))
    return None


def _scene_models(
        markup: str, base: str,
        flashvars: Optional[Dict[str, Any]] = None) -> List[Dict[str, str]]:
    models: List[Dict[str, str]] = []
    if flashvars is None:
        flashvars = _find_flashvars(markup)
    start = markup.find('<div id="tab_video_info"')
    if start < 0:
        start = markup.find('<div class="block-details"')
    scope = markup[start:] if start >= 0 else (markup or "")
    end = scope.find('<div id="tab_report_error"')
    if end < 0:
        end = scope.find('<div id="tab_screenshots"')
    if end > 0:
        scope = scope[:end]

    for match in re.finditer(r"<a\b([^>]*)>(.*?)</a>", scope, re.S | re.I):
        href = _attr(match.group(1), "href")
        if not href:
            continue
        absolute = urljoin(base, html.unescape(href))
        if not re.search(r"/fetish-models/[^/?#]+/?(?:[?#]|$)", absolute,
                         re.I):
            continue
        name = _clean(match.group(2))
        if name:
            models.append({"name": name, "url": absolute})

    if not models:
        for name in str(flashvars.get("video_models") or "").split(","):
            name = _clean(name)
            if name:
                models.append({"name": name})
    return models


def _formats(flashvars: Dict[str, Any], page_url: str) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    seen_urls = set()
    pairs = [
        ("video_url", "video_url_text"),
        ("video_alt_url", "video_alt_url_text"),
    ]
    for index in range(2, 9):
        pairs.append((f"video_alt_url{index}", f"video_alt_url{index}_text"))

    for url_key, label_key in pairs:
        source = flashvars.get(url_key)
        if not source:
            continue
        format_url = urljoin(page_url, str(source))
        if format_url in seen_urls:
            continue
        seen_urls.add(format_url)
        label = str(flashvars.get(label_key) or flashvars.get("postfix") or "")
        height = _height(label) or _height(format_url)
        ext = determine_ext(format_url) or "mp4"
        entry: Dict[str, Any] = {
            "url": format_url,
            "ext": ext,
            "http_headers": {
                "User-Agent": _USER_AGENT,
                "Referer": page_url,
            },
        }
        if height:
            entry["height"] = height
        entry["_label"] = label or (f"{height}p" if height else ext)
        entries.append(entry)

    entries.sort(key=lambda item: item.get("height") or 0)
    used_ids = set()
    for entry in entries:
        label = entry.pop("_label")
        format_id = f"{entry['height']}p" if entry.get("height") else label
        base = format_id
        index = 2
        while format_id in used_ids:
            format_id = f"{base}-{index}"
            index += 1
        used_ids.add(format_id)
        entry["format_id"] = format_id
    return entries


class HeavyFetishIE(InfoExtractor):
    IE_NAME = "heavyfetish"
    _VALID_URL = r"""(?x)
        https?://(?:www\.)?heavyfetish\.com/
        (?:
            videos/
            (?:
                (?P<id>\d+)(?:/(?P<id_slug>[^/?#]+))?
              | (?P<slug>[^/?#]+)
            )
          | embed/(?P<embed_id>\d+)
        )/?(?:[?#].*)?$
    """

    _TESTS = [
        {
            "url": (
                "https://heavyfetish.com/videos/91280/"
                "sex-and-submission-katrina-colt/"
            ),
            "info_dict": {
                "id": "91280",
                "ext": "mp4",
                "title": "Sex and Submission - Katrina Colt",
                "duration": 3675,
                "upload_date": "20250307",
                "age_limit": 18,
                "uploader": "HeavyFetish",
            },
            "params": {"skip_download": True},
        },
        {
            "url": (
                "https://heavyfetish.com/videos/"
                "sensually-training-charlotte/"
            ),
            "only_matching": True,
        },
        {
            "url": "https://heavyfetish.com/embed/91280/",
            "only_matching": True,
        },
    ]

    def _curl_cffi_webpage(self, url: str, video_id: str) -> str:
        try:
            from curl_cffi import requests as curl_requests
        except ImportError as exc:
            raise ExtractorError(_CURL_CFFI_ERROR, expected=True) from exc

        kwargs: Dict[str, Any] = {
            "impersonate": _IMPERSONATE,
            "timeout": 30,
            "headers": {
                "User-Agent": _USER_AGENT,
                "Accept": (
                    "text/html,application/xhtml+xml,application/xml;q=0.9,"
                    "image/avif,image/webp,*/*;q=0.8"
                ),
                "Accept-Language": "en-US,en;q=0.9",
                "Referer": _BASE,
            },
            "allow_redirects": True,
        }
        proxy = _proxy()
        if not proxy and self._downloader is not None:
            proxy = (self._downloader.params or {}).get("proxy")
        if proxy:
            proxy = _normalize_proxy(proxy)

        self.to_screen(f"{video_id}: retrying page with curl_cffi")
        attempts = [proxy, None] if proxy else [None]
        last_error = None
        for attempt_proxy in attempts:
            request_kwargs = dict(kwargs)
            if attempt_proxy:
                request_kwargs["proxies"] = {
                    "http": attempt_proxy, "https": attempt_proxy}
            try:
                response = curl_requests.get(url, **request_kwargs)
            except Exception as exc:
                last_error = ExtractorError(
                    f"HeavyFetish request failed with curl_cffi: {exc}",
                    expected=True,
                )
                if attempt_proxy:
                    continue
                raise last_error from exc

            challenge = (
                response.status_code in (403, 429, 503)
                or _looks_like_challenge(response.text)
            )
            if attempt_proxy and challenge:
                continue
            if response.status_code >= 400:
                if challenge:
                    raise ExtractorError(_CHALLENGE_ERROR, expected=True)
                raise ExtractorError(
                    f"HeavyFetish returned HTTP {response.status_code}",
                    expected=True,
                )
            if _looks_like_challenge(response.text):
                raise ExtractorError(_CHALLENGE_ERROR, expected=True)
            return response.text
        if last_error is not None:
            raise last_error
        raise ExtractorError(_CHALLENGE_ERROR, expected=True)

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        display_id = (
            mobj.group("id_slug")
            or mobj.group("slug")
            or mobj.group("id")
            or mobj.group("embed_id")
        )
        page_url = url

        try:
            webpage = self._download_webpage(
                page_url,
                display_id,
                note="Downloading video page",
                headers={"User-Agent": _USER_AGENT, "Referer": _BASE},
            )
            if _looks_like_challenge(webpage):
                raise ExtractorError(_CHALLENGE_ERROR, expected=True)
        except Exception:
            webpage = self._curl_cffi_webpage(page_url, display_id)

        canonical = _canonical_url(webpage, page_url)
        flashvars = _find_flashvars(webpage)

        title = _clean_title(flashvars.get("video_title"))
        if not title:
            title = _clean_title(_meta(webpage, "og:title"))
        if not title:
            title = _clean_title(self._og_search_title(webpage, default=None))
        if not title:
            title = _clean_title(
                self._html_extract_title(webpage, default=None))
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        video_id = str(
            flashvars.get("video_id")
            or mobj.group("embed_id")
            or mobj.group("id")
            or display_id
        )

        formats = _formats(flashvars, page_url)
        if not formats:
            video_tag = re.search(
                r'<video\b[^>]*\bsrc\s*=\s*(["\'])(.*?)\1',
                webpage, re.S | re.I)
            if video_tag:
                format_url = urljoin(page_url, html.unescape(video_tag.group(2)))
                formats = [{
                    "url": format_url,
                    "ext": determine_ext(format_url) or "mp4",
                    "http_headers": {
                        "User-Agent": _USER_AGENT,
                        "Referer": page_url,
                    },
                    "format_id": "source",
                }]
        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True)

        upload_date = _parse_date(_meta(webpage, "video:release_date"))
        duration = _scene_duration(webpage, flashvars)

        thumbnail = (
            _meta(webpage, "og:image")
            or flashvars.get("preview_url")
        )
        if thumbnail:
            thumbnail = urljoin(page_url, thumbnail)

        models = _scene_models(webpage, page_url, flashvars)
        model_url = next(
            (item["url"] for item in models if item.get("url")), None)
        uploader = models[0]["name"] if models else "HeavyFetish"
        uploader_id = None
        uploader_url = None
        if model_url:
            match = re.search(r"/fetish-models/([^/?#]+)/?", model_url)
            if match:
                uploader_id = match.group(1)
                uploader_url = model_url

        categories = [
            name.strip()
            for name in str(flashvars.get("video_categories") or "").split(",")
            if name.strip()
        ]
        tags = [
            name.strip()
            for name in str(flashvars.get("video_tags") or "").split(",")
            if name.strip()
        ]

        info: Dict[str, Any] = {
            "id": video_id,
            "display_id": display_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": canonical,
            "thumbnail": thumbnail,
            "duration": duration,
            "upload_date": upload_date,
            "uploader": uploader,
            "categories": categories,
            "tags": tags,
        }
        if uploader_id:
            info["uploader_id"] = uploader_id
        if uploader_url:
            info["uploader_url"] = uploader_url
        return info

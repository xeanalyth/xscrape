"""yt-dlp extractor plugin for pimpbunny.com.

PimpBunny is a KVS site with a renamed ``flashvars`` object.  The watch page
contains the full title, model, category/tag list, poster and every progressive
MP4 rendition in that object; the embed page contains the player metadata but
not the JSON-LD block.

The public site is behind BunnyShield.  A direct request can receive a
proof-of-work challenge, so when yt-dlp's normal downloader is challenged the
extractor retries with ``curl_cffi`` TLS impersonation and the proxy configured
in the environment (``PIMPBUNNY_PROXY``, ``HTTPS_PROXY`` or ``ALL_PROXY``).
``socks5://`` is normalized to ``socks5h://``.  If curl_cffi is not installed,
the extractor raises a clear error instead of trying to solve the challenge.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/pimpbunny
    ln -s "$PWD/yt_dlp_plugins" \
        ~/.config/yt-dlp/plugins/pimpbunny/yt_dlp_plugins
"""

from __future__ import annotations

import datetime
import html
import json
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

__all__ = ["PimpBunnyIE"]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
_BASE = "https://pimpbunny.com"
_IMPERSONATE = os.environ.get("PIMPBUNNY_IMPERSONATE", "chrome")
_PROXY_ENV_VARS = (
    "PIMPBUNNY_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
_CURL_CFFI_ERROR = (
    "PimpBunny is behind BunnyShield. Install curl_cffi in the Python running "
    "yt-dlp (pip install curl_cffi) and point PIMPBUNNY_PROXY, HTTPS_PROXY or "
    "ALL_PROXY at a working proxy; socks5:// is normalized to socks5h://."
)
_CHALLENGE_ERROR = (
    "PimpBunny returned its BunnyShield proof-of-work challenge instead of the "
    "video page. Route yt-dlp through a proxy (PIMPBUNNY_PROXY, HTTPS_PROXY or "
    "ALL_PROXY) and ensure curl_cffi is installed."
)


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
        or re.search(
            r"(?is)<title>\s*(?:just a moment|attention required|access denied)",
            head,
        )
    )


def _clean_title(value: Any) -> str:
    text = re.sub(r"<[^>]+>", "", str(value or ""))
    text = html.unescape(text).strip()
    text = re.sub(
        r"\s*(?:[|/]\s*PimpBunny(?:\.com)?\s*$|-\s*PimpBunny(?:\.com)?\s*$)",
        "",
        text,
        flags=re.I,
    )
    return " ".join(text.split())


def _js_unescape(value: str) -> str:
    def replace(match: re.Match[str]) -> str:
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
    match = re.search(r"\bvideo_id\s*:\s*['\"]?\d+", markup)
    if not match:
        return {}
    start = markup.rfind("{", 0, match.start())
    if start < 0:
        return {}
    block = _extract_balanced(markup, start)
    return _parse_flashvars(block) if block else {}


def _unwrap_astro(value: Any) -> Any:
    """Flatten Astro's ``[0, value]`` / ``[1, [items]]`` island encoding."""
    if isinstance(value, list):
        if len(value) == 2 and value[0] in (0, 1):
            return _unwrap_astro(value[1])
        return [_unwrap_astro(item) for item in value]
    if isinstance(value, dict):
        return {key: _unwrap_astro(item) for key, item in value.items()}
    return value


def _astro_player(markup: str) -> Dict[str, Any]:
    """Read the OpenPlayer island props used by the current watch page."""
    for match in re.finditer(
            r"<astro-island\b[^>]*\bprops=\"([^\"]*)\"", markup, re.I):
        try:
            data = json.loads(html.unescape(match.group(1)))
        except (ValueError, TypeError):
            continue
        if not isinstance(data, dict) or not (
                "videoId" in data or "sources" in data):
            continue
        data = _unwrap_astro(data)
        sources = []
        initial = data.get("initialSource")
        if isinstance(initial, str) and initial:
            sources.append({"src": initial, "name": "source"})
        raw_sources = data.get("sources")
        if isinstance(raw_sources, list):
            sources.extend(
                item for item in raw_sources
                if isinstance(item, dict) and item.get("src"))
        if not sources:
            continue
        out: Dict[str, Any] = {}
        if data.get("videoId") is not None:
            out["video_id"] = data["videoId"]
        keys = ["video_url", "video_alt_url"]
        keys += [f"video_alt_url{index}" for index in range(2, 9)]
        for index, source in enumerate(sources[:len(keys)]):
            key = keys[index]
            out[key] = source.get("src")
            out[f"{key}_text"] = (
                source.get("name") or source.get("quality") or "")
        return out
    return {}


def _json_ld(markup: str) -> Dict[str, Any]:
    for match in re.finditer(
            r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>'
            r"(.*?)</script>",
            markup,
            re.S | re.I):
        try:
            data = json.loads(html.unescape(match.group(1)).strip())
        except (ValueError, TypeError):
            continue
        candidates = data if isinstance(data, list) else [data]
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            kind = str(candidate.get("@type") or "").casefold()
            if not kind or "video" in kind:
                return candidate
    return {}


def _meta(markup: str, name: str) -> Optional[str]:
    wanted = name.casefold()
    for tag in re.findall(r"<meta\b[^>]*>", markup, re.I):
        key = None
        for attr in ("property", "name"):
            match = re.search(
                rf'\b{attr}\s*=\s*(["\'])(.*?)\1', tag, re.S | re.I)
            if match:
                key = html.unescape(match.group(2)).strip().casefold()
                break
        if key != wanted:
            continue
        content = re.search(
            r'\bcontent\s*=\s*(["\'])(.*?)\1', tag, re.S | re.I)
        if content:
            return html.unescape(content.group(2)).strip()
    return None


def _canonical_url(markup: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", markup, re.I):
        rel = re.search(r'\brel\s*=\s*(["\'])(.*?)\1', tag, re.I)
        if not rel or "canonical" not in rel.group(2).casefold().split():
            continue
        href = re.search(r'\bhref\s*=\s*(["\'])(.*?)\1', tag, re.I)
        if href:
            return urljoin(fallback, html.unescape(href.group(2)).strip())
    return fallback


def _upload_date(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", text)
    if match:
        return "".join(match.groups())
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if match:
        year, month, day = (int(part) for part in match.groups())
        try:
            return datetime.date(year, month, day).strftime("%Y%m%d")
        except ValueError:
            return None
    return None


def _height(value: Any) -> Optional[int]:
    text = str(value or "")
    match = re.search(r"(?<!\d)(\d{3,4})\s*p\b", text, re.I)
    if match:
        return int(match.group(1))
    match = re.fullmatch(r"\s*(\d{3,4})\s*", text)
    return int(match.group(1)) if match else None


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
        label = flashvars.get(label_key) or flashvars.get("postfix") or ""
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


class PimpBunnyIE(InfoExtractor):
    _VALID_URL = r"""(?x)
        https?://(?:www\.)?pimpbunny\.com/
        (?:
            videos/(?P<slug>[^/?#]+)/?
          | embed/(?P<embed_id>\d+)/?
        )
    """

    _TESTS = [
        {
            "url": (
                "https://pimpbunny.com/videos/"
                "aria-taylor-gags-while-trying-to-fit-a-bbc-dildo-in-her-mouth/"
            ),
            "info_dict": {
                "id": "629731",
                "ext": "mp4",
                "title": (
                    "Aria Taylor Gags While Trying To Fit A BBC Dildo In Her "
                    "Mouth"
                ),
                "upload_date": "20261202",
                "duration": 460,
                "age_limit": 18,
                "uploader": "Aria Taylor",
            },
            "params": {"skip_download": True},
        },
        {
            "url": (
                "https://pimpbunny.com/videos/"
                "aria-taylor-gags-while-trying-to-fit-a-bbc-dildo-in-her-mouth/"
            ),
            "only_matching": True,
        },
        {
            "url": "https://pimpbunny.com/embed/629731/",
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
                "Referer": f"{_BASE}/",
            },
            "allow_redirects": True,
        }
        proxy = _proxy()
        if not proxy and self._downloader is not None:
            proxy = (self._downloader.params or {}).get("proxy")
        if proxy:
            kwargs["proxies"] = {
                "http": _normalize_proxy(proxy),
                "https": _normalize_proxy(proxy),
            }

        self.to_screen(f"{video_id}: retrying page with curl_cffi")
        try:
            response = curl_requests.get(url, **kwargs)
        except Exception as exc:
            raise ExtractorError(
                f"PimpBunny request failed with curl_cffi: {exc}",
                expected=True,
            ) from exc

        if response.status_code >= 400:
            if response.status_code in (403, 429, 503):
                raise ExtractorError(_CHALLENGE_ERROR, expected=True)
            raise ExtractorError(
                f"PimpBunny returned HTTP {response.status_code}",
                expected=True,
            )
        if _looks_like_challenge(response.text):
            raise ExtractorError(_CHALLENGE_ERROR, expected=True)
        return response.text

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        display_id = mobj.group("slug") or mobj.group("embed_id")
        page_url = url

        try:
            webpage = self._download_webpage(
                page_url,
                display_id,
                note="Downloading video page",
                headers={"User-Agent": _USER_AGENT, "Referer": f"{_BASE}/"},
            )
            if _looks_like_challenge(webpage):
                raise ExtractorError(_CHALLENGE_ERROR, expected=True)
        except Exception:
            webpage = self._curl_cffi_webpage(page_url, display_id)

        canonical = _canonical_url(webpage, page_url)
        flashvars = _find_flashvars(webpage)
        astro = _astro_player(webpage)
        if astro:
            flashvars = {**astro, **flashvars}
        jsonld = _json_ld(webpage)

        title = _clean_title(flashvars.get("video_title"))
        if not title:
            title = _clean_title(jsonld.get("name"))
        if not title:
            title = _clean_title(
                self._og_search_title(webpage, default=None))
        if not title:
            title = _clean_title(
                self._html_extract_title(webpage, default=None))
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        video_id = str(
            flashvars.get("video_id")
            or mobj.group("embed_id")
            or display_id
        )

        formats = _formats(flashvars, page_url)
        if not formats:
            # Some pages only expose the JSON-LD contentUrl.
            content_url = jsonld.get("contentUrl")
            if content_url:
                formats = [{
                    "url": urljoin(page_url, str(content_url)),
                    "ext": determine_ext(str(content_url)) or "mp4",
                    "http_headers": {
                        "User-Agent": _USER_AGENT,
                        "Referer": page_url,
                    },
                    "format_id": "content",
                }]
        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True)

        duration = parse_duration(jsonld.get("duration"))
        if duration is None:
            duration = parse_duration(
                flashvars.get("duration")
                or flashvars.get("video_duration"))
        if duration is None:
            duration = parse_duration(
                self._og_search_property(
                    "video:duration", webpage, default=None))

        upload_date = _upload_date(jsonld.get("uploadDate"))
        if upload_date is None:
            upload_date = _upload_date(flashvars.get("video_date"))

        descriptions = [
            flashvars.get("video_description"),
            jsonld.get("description"),
        ]
        description = None
        for candidate in descriptions:
            candidate = _clean_title(candidate)
            if candidate and candidate.casefold() != title.casefold():
                description = candidate
                break

        thumbnail = (
            jsonld.get("thumbnailUrl")
            or self._og_search_thumbnail(webpage, default=None)
            or flashvars.get("preview_url")
        )

        models = [
            name.strip()
            for name in str(flashvars.get("video_models") or "").split(",")
            if name.strip()
        ]
        model_urls = re.findall(
            r'<div\b[^>]*class="[^"]*pages-view-video-model-title[^"]*"'
            r'[^>]*>\s*<a\b[^>]*href=["\']([^"\']+)["\']',
            webpage,
            re.I,
        )
        uploader = models[0] if models else "PimpBunny"
        uploader_id = None
        uploader_url = None
        if model_urls:
            match = re.search(r"/onlyfans-creators/([^/?#]+)/", model_urls[0])
            if match:
                uploader_id = match.group(1)
                uploader_url = urljoin(page_url, model_urls[0])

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
            "thumbnail": urljoin(page_url, str(thumbnail)) if thumbnail else None,
            "description": description,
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

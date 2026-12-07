"""Local yt-dlp extractor for spankbang.com.

The bundled extractor already understands most of the page, but SpankBang is
behind Cloudflare: a plain HTTP client gets ``HTTP Error 403: Forbidden`` and
the mobile site / stream API are challenged as well.  yt-dlp can pass the
challenge only when it uses a TLS impersonation target (``curl_cffi``).

The current page has also moved its stream URLs into a JavaScript object::

    var stream_data = {'240p': [...], ..., 'm3u8': [...], ...};

and only falls back to ``/api/videos/stream`` (with ``data-streamkey``) for
embed pages or pages without that object.  This plugin reads the current
payload, supports the API fallback, and reports a useful error when
impersonation is unavailable instead of a bare 403.
"""

import json
import re
from urllib.parse import urljoin, urlsplit

from yt_dlp.extractor.spankbang import SpankBangIE as _BuiltinSpankBangIE
from yt_dlp.utils import (
    ExtractorError,
    clean_html,
    determine_ext,
    int_or_none,
    js_to_json,
    parse_duration,
    parse_iso8601,
    parse_resolution,
    str_to_int,
    url_or_none,
    urlencode_postdata,
)

BASE = "https://spankbang.com"
# Cloudflare fingerprints the whole header set.  With a curl_cffi
# impersonation target, yt-dlp supplies the matching browser headers itself;
# overriding Accept / Upgrade-Insecure-Requests causes a 403, so only the
# Referer is added here.
BROWSER_HEADERS = {"Referer": f"{BASE}/"}

CLOUDFLARE_ERROR = (
    "SpankBang is protected by Cloudflare and did not return the video page. "
    "yt-dlp needs TLS impersonation to pass the challenge; install curl_cffi "
    "(pip install curl_cffi, or pip install \"yt-dlp[default]\") and retry. "
    "The mobile site and the /api/videos/stream endpoint are protected too."
)


def _obj(value):
    return value if isinstance(value, dict) else {}


def _list(value):
    return value if isinstance(value, list) else []


def _dedupe(values):
    seen = set()
    result = []
    for value in values:
        if not value:
            continue
        key = str(value)
        if key not in seen:
            seen.add(key)
            result.append(key)
    return result


def _search(webpage, pattern):
    match = re.search(pattern, webpage, re.S)
    return match.group("value") if match else None


def _js_object_after(webpage, pattern):
    """Return the JavaScript object literal that follows *pattern*."""
    match = re.search(pattern, webpage)
    if not match:
        return {}

    text = webpage[match.end():]
    start = text.find("{")
    if start < 0:
        return {}

    depth = 0
    in_string = None
    escaped = False
    end = None
    for index, char in enumerate(text[start:], start):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == in_string:
                in_string = None
        else:
            if char in "\"'":
                in_string = char
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    end = index + 1
                    break

    if end is None:
        return {}

    raw = text[start:end]
    for parser in (json.loads, lambda value: json.loads(js_to_json(value))):
        try:
            data = parser(raw)
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict):
            return data
    return {}


def _first_url(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str) and item:
                return item
    return None


def _quality_height(format_id):
    match = re.match(r"^(\d{3,4})p$", str(format_id or ""), re.I)
    if match:
        return int(match.group(1))
    if str(format_id).casefold() == "4k":
        return 2160
    resolution = parse_resolution(format_id)
    return resolution.get("height")


def _looks_like_cloudflare(webpage):
    head = (webpage or "")[:20000]
    return bool(
        re.search(
            r"(?is)<title>\s*(?:just a moment\.\.\.|attention required!?|"
            r"access denied)\s*</title>",
            head,
        )
        or "cf-error-details" in head
        or ("Just a moment..." in head and "challenge-platform" in head)
    )


def _looks_removed(webpage):
    return bool(re.search(
        r'<[^>]+\b(?:id|class)=["\']video_removed', webpage or ""))


def _is_impersonation_error(message):
    lower = (message or "").lower()
    return (
        "impersonate target" in lower
        or "impersonation" in lower and "not available" in lower
        or "curl_cffi" in lower
    )


def _is_cloudflare_error(message):
    lower = (message or "").lower()
    return (
        "http error 403" in lower
        or "forbidden" in lower
        or "just a moment" in lower
        or "cloudflare" in lower
    )


class SpankBangIE(_BuiltinSpankBangIE, plugin_name="local"):
    _VALID_URL = r"""(?x)
                    https?://
                        (?:
                            (?:[^/]+\.)?
                            spankbang\.(?:com|party|studio|site|porn)
                        )
                        /
                        (?P<id>[\da-z]+)
                        /(?:video|play|embed)\b
                    """
    _TESTS = [{
        "url": (
            "https://spankbang.com/7xazo/video/"
            "vixen+perfect+models+sonya+lika+have+passionate+threesome"
        ),
        "info_dict": {
            "id": "7xazo",
            "ext": "mp4",
            "title": "VIXEN Perfect models Sonya & Lika have passionate threesome",
            "age_limit": 18,
        },
        "params": {"skip_download": "m3u8"},
    }, {
        "url": "https://spankbang.com/7xazo/embed/",
        "only_matching": True,
    }, {
        "url": "https://m.spankbang.com/1o2de/video/can+t+remember+her+name",
        "only_matching": True,
    }]

    def _add_url(self, formats, seen, format_id, url, video_id, webpage_url):
        format_url = url_or_none(_first_url(url))
        if not format_url or format_url in seen:
            return
        seen.add(format_url)

        ext = determine_ext(format_url)
        if ext == "m3u8":
            parsed = self._extract_m3u8_formats(
                format_url, video_id, "mp4",
                entry_protocol="m3u8_native", m3u8_id=format_id,
                fatal=False)
            for fmt in parsed:
                fmt.setdefault("http_headers", {})["Referer"] = webpage_url
            formats.extend(parsed)
        elif ext == "mpd":
            parsed = self._extract_mpd_formats(
                format_url, video_id, mpd_id="dash", fatal=False)
            for fmt in parsed:
                fmt.setdefault("http_headers", {})["Referer"] = webpage_url
            formats.extend(parsed)
        else:
            formats.append({
                "format_id": format_id,
                "url": format_url,
                "ext": ext or "mp4",
                "height": _quality_height(format_id),
                "http_headers": {"Referer": webpage_url},
            })

    def _formats_from_stream_data(self, stream_data, video_id, webpage_url):
        formats = []
        seen = set()
        if not isinstance(stream_data, dict):
            return formats

        master_hls = _first_url(
            stream_data.get("m3u8") or stream_data.get("hls"))
        if master_hls:
            self._add_url(
                formats, seen, "hls", master_hls, video_id, webpage_url)

        for key, value in stream_data.items():
            if not isinstance(value, (str, list)):
                continue
            if key in ("m3u8", "hls"):
                continue
            if key.startswith("m3u8_"):
                if master_hls:
                    continue
                self._add_url(
                    formats, seen, f"hls-{key[5:]}", value,
                    video_id, webpage_url)
                continue
            if key == "mpd":
                self._add_url(
                    formats, seen, "dash", value, video_id, webpage_url)
                continue
            if re.match(r"^(?:\d{3,4}p|4k)$", key, re.I):
                self._add_url(
                    formats, seen, f"http-{key}", value,
                    video_id, webpage_url)
        return formats

    def _formats_from_legacy_keys(self, webpage, video_id, webpage_url):
        formats = []
        seen = set()
        for match in re.finditer(
                r"stream_url_(?P<id>[^\s=]+)\s*=\s*"
                r"([\"'])(?P<url>(?:(?!\2).)+)\2", webpage):
            format_id = match.group("id")
            self._add_url(
                formats, seen, format_id, match.group("url"),
                video_id, webpage_url)
        return formats

    def _formats_from_source_tag(self, webpage, video_id, webpage_url):
        source = _search(
            webpage,
            r'id=["\']main_video_player["\'](?s:.*?)'
            r'<source[^>]+src=["\'](?P<value>[^"\']+)',
        )
        if not source:
            return []
        formats = []
        self._add_url(
            formats, set(), "http-main", source, video_id, webpage_url)
        return formats

    def _formats_from_api(self, webpage, video_id, webpage_url):
        stream_key = _search(
            webpage, r'data-streamkey=["\'](?P<value>[^"\']+)')
        if not stream_key:
            return []

        try:
            stream = self._download_json(
                f"{BASE}/api/videos/stream", video_id,
                "Downloading stream JSON",
                data=urlencode_postdata({"id": stream_key, "data": 0}),
                headers={
                    "Referer": webpage_url,
                    "X-Requested-With": "XMLHttpRequest",
                },
                impersonate=True,
            )
        except ExtractorError as exc:
            if (_is_impersonation_error(str(exc))
                    or _is_cloudflare_error(str(exc))):
                raise ExtractorError(CLOUDFLARE_ERROR, expected=True) from exc
            raise

        return self._formats_from_stream_data(
            _obj(stream), video_id, webpage_url)

    def _extract_owner(self, webpage):
        owner_start = webpage.find('data-testid="owner-details"')
        if owner_start < 0:
            owner_start = webpage.find("data-testid='owner-details'")
        if owner_start < 0:
            return None, None, None

        owner = webpage[owner_start:owner_start + 12000]
        for match in re.finditer(
                r'<a[^>]+href=["\'](?P<href>/[^"\']+/channel/[^"\']+)'
                r'["\'][^>]*>(?P<body>.*?)</a>',
                owner, re.S):
            name = clean_html(match.group("body"))
            if not name:
                continue
            href = match.group("href")
            channel_id = None
            id_match = re.match(r"/([^/]+)/channel/", href)
            if id_match:
                channel_id = id_match.group(1)
            slug = urlsplit(href).path.rstrip("/").split("/")[-1]
            return name, urljoin(BASE, href), (slug, channel_id)

        return None, None, None

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group("id")
        # /<id>/video/x redirects to the current full slug.  It also works for
        # embed and play URLs, and avoids stale or removed slugs.
        video_url = f"{BASE}/{video_id}/video/x"

        try:
            webpage, urlh = self._download_webpage_handle(
                video_url, video_id,
                note="Downloading video page",
                headers=BROWSER_HEADERS,
                impersonate=True,
            )
        except ExtractorError as exc:
            message = str(exc)
            if _is_impersonation_error(message):
                raise ExtractorError(CLOUDFLARE_ERROR, expected=True) from exc
            if _is_cloudflare_error(message):
                raise ExtractorError(CLOUDFLARE_ERROR, expected=True) from exc
            if "http error 404" in message.lower() or "not found" in message.lower():
                raise ExtractorError(
                    f"Video {video_id} is not available", expected=True) from exc
            raise

        if _looks_like_cloudflare(webpage):
            raise ExtractorError(CLOUDFLARE_ERROR, expected=True)

        if _looks_removed(webpage):
            raise ExtractorError(
                f"Video {video_id} is not available", expected=True)

        final_url = getattr(urlh, "url", None) or video_url
        stream_data = _js_object_after(
            webpage, r"(?:var|window\.)\s*stream_data\s*=\s*")

        formats = self._formats_from_stream_data(
            stream_data, video_id, final_url)
        if not formats:
            formats = self._formats_from_legacy_keys(
                webpage, video_id, final_url)
        if not formats:
            formats = self._formats_from_source_tag(
                webpage, video_id, final_url)
        if not formats:
            formats = self._formats_from_api(
                webpage, video_id, final_url)

        if not formats:
            raise ExtractorError(
                "No video formats found; SpankBang may be showing a "
                "removed video or a new player payload.",
                expected=True)

        title = _search(
            webpage,
            r'<h1[^>]*\bdata-testid=["\']?video-title["\']?[^>]*>'
            r'(?P<value>.*?)</h1>',
        )
        title = clean_html(title) if title else None
        if not title:
            title = self._og_search_title(webpage, default=None)
        if title:
            title = re.sub(r"(?i)\s+-\s+SpankBang\s*$", "", title).strip()
        title = title or video_id

        description = _search(
            webpage,
            r'<div[^>]*\bdata-testid=["\']?video-description["\']?[^>]*>'
            r'(?P<value>.*?)</div>',
        )
        description = clean_html(description) if description else None
        if not description:
            description = self._og_search_description(webpage, default=None)

        thumbnails = []
        for value in (
                _obj(stream_data).get("cover_image"),
                self._og_search_thumbnail(webpage, default=None),
                _obj(stream_data).get("thumbnail"),
        ):
            if value:
                thumbnails.append(value)
        poster = _search(
            webpage,
            r'id=["\']main_video_player["\'][^>]*\bposter=["\']'
            r'(?P<value>[^"\']+)',
        )
        if poster:
            thumbnails.append(poster)
        thumbnails = [
            thumb for thumb in _dedupe(thumbnails) if url_or_none(thumb)
        ]

        duration = int_or_none(_obj(stream_data).get("length"))
        if duration is None:
            duration = parse_duration(self._search_regex(
                r'<div[^>]+\bclass=["\']right_side[^>]+>\s*'
                r'<span>([^<]+)',
                webpage, "duration", default=None))
        if duration is None:
            duration = parse_duration(_search(
                webpage,
                r'data-testid=["\']?video-item-length["\']?[^>]*>'
                r'(?P<value>[^<]+)',
            ))

        raw_date = _search(
            webpage, r'<time[^>]+\bdatetime=["\'](?P<value>[^"\']+)')
        timestamp = parse_iso8601(raw_date)
        upload_date = (
            raw_date[:10].replace("-", "")
            if raw_date and re.match(r"\d{4}-\d{2}-\d{2}", raw_date)
            else None
        )

        view_count = str_to_int(_search(
            webpage, r"window\.viewCount\s*=\s*['\"](?P<value>[\d,.]+)"))
        if view_count is None:
            view_count = str_to_int(self._search_regex(
                r"([\d,.]+)\s+plays", webpage, "view count", default=None))

        uploader, uploader_url, channel = self._extract_owner(webpage)
        uploader_id = channel[0] if channel else None
        channel_id = channel[1] if channel else None

        tags = []
        tag_block = webpage
        tag_start = webpage.find('data-testid="video-tags"')
        if tag_start >= 0:
            tag_block = webpage[tag_start:tag_start + 30000]
        for match in re.finditer(
                r'<a[^>]+href=["\']/s/[^"\']+["\'][^>]*>(.*?)</a>',
                tag_block, re.S):
            tag = clean_html(match.group(1))
            if tag:
                tags.append(tag)

        keywords = _search(
            webpage, r"var\s+live_keywords\s*=\s*['\"](?P<value>[^'\"]*)")
        if keywords:
            seen = {tag.casefold() for tag in tags}
            for tag in keywords.split(","):
                tag = tag.strip()
                if (tag and tag.casefold() != "sb_verified"
                        and tag.casefold() not in seen):
                    tags.append(tag)
                    seen.add(tag.casefold())
        tags = _dedupe(tags)

        return {
            "id": video_id,
            "display_id": (
                urlsplit(final_url).path.rstrip("/").split("/")[-1]
                if "/video/" in final_url else video_id
            ),
            "title": title,
            "description": description,
            "thumbnails": [{"url": thumb} for thumb in thumbnails],
            "thumbnail": thumbnails[0] if thumbnails else None,
            "duration": duration,
            "timestamp": timestamp,
            "upload_date": upload_date,
            "uploader": uploader,
            "uploader_id": uploader_id,
            "uploader_url": uploader_url,
            "channel": uploader,
            "channel_id": channel_id,
            "channel_url": uploader_url,
            "tags": tags,
            "view_count": view_count,
            "age_limit": self._rta_search(webpage) or 18,
            "webpage_url": (
                self._og_search_property("url", webpage, default=None)
                or final_url
                or url
            ),
            "formats": formats,
            "_format_sort_fields": ("res", "tbr", "proto"),
        }


class SpankBangMirrorIE(SpankBangIE):
    """Handle SpankBang mirror domains the bundled regex does not match.

    yt-dlp checks the bundled ``SpankBangIE`` regex before consulting a plugin
    override, so mirror-only hosts need a sibling class.  The extraction path
    is inherited unchanged.
    """

    PLUGIN_NAME = None
    IE_NAME = "SpankBang (mirror)"
    _TESTS = []
    _VALID_URL = r"""(?x)
                    https?://
                        (?:[^/]+\.)?
                        spankbang\.(?:party|studio|site|porn)
                        /
                        (?P<id>[\da-z]+)
                        /(?:video|play|embed)\b
                    """

    @classmethod
    def ie_key(cls):
        return "SpankBangMirror"

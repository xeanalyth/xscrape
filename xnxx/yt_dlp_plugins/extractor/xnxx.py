"""Local yt-dlp extractor for xnxx.com.

The bundled extractor still looks for the old ``setVideoUrl*`` and
``setVideoHLS`` calls.  The current video page instead creates a
``new HTML5Player('html5video', '<numeric id>', {...})`` and asks
``/html5player/getvideo/<encoded id>/<cdn id>`` for the stream URLs.  That
endpoint returns ``hls`` plus ``mp4_low``/``mp4_high``.  Embed pages
(``/embedframe/<id>``) still inline ``setVideoUrlLow``/``setVideoUrlHigh``/
``setVideoHLS``.

The plugin normalises every input URL to the canonical
``https://www.xnxx.com/video-<id>/x`` page, which redirects to the current
slug and works for old ``video<id>`` URLs and embed frames alike.
"""

import json
import re
import time
from urllib.parse import urljoin, urlsplit

from yt_dlp.extractor.xnxx import XNXXIE as _BuiltinXNXXIE
from yt_dlp.utils import (
    ExtractorError,
    clean_html,
    determine_ext,
    int_or_none,
    js_to_json,
    parse_duration,
    parse_iso8601,
    str_or_none,
    str_to_int,
    url_or_none,
)

DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

BASE = "https://www.xnxx.com"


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


def _js_object_after(webpage, pattern):
    """Return the object literal that follows *pattern*.

    The object is scanned with a small string-aware brace counter rather than
    a greedy regex, then decoded as JSON (or strict-ish JavaScript if the site
    uses single quotes).
    """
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


def _player_meta(webpage):
    """Return the metadata object passed to ``new HTML5Player(...)``."""
    return _js_object_after(
        webpage,
        r"new\s+HTML5Player\(\s*['\"]html5video['\"]\s*,\s*"
        r"['\"][^'\"]+['\"]\s*,\s*",
    )


def _player_ids(webpage):
    numeric_id = _search(
        webpage,
        r"new\s+HTML5Player\(\s*['\"]html5video['\"]\s*,\s*"
        r"['\"](?P<value>\d+)['\"]",
    )
    encoded_id = _search(
        webpage, r"setEncodedIdVideo\(\s*['\"](?P<value>[^'\"]+)['\"]")
    cdn_id = _search(
        webpage, r"setIdCdnHLS\(\s*['\"](?P<value>\d+)['\"]")
    if not cdn_id:
        cdn_id = _search(webpage, r"setIdCDN\(\s*['\"](?P<value>\d+)['\"]")
    return numeric_id, encoded_id, cdn_id


def _search(webpage, pattern):
    match = re.search(pattern, webpage)
    return match.group("value") if match else None


def _format_height(format_id):
    match = re.search(r"(\d{3,4})[pP]", str(format_id or ""))
    return int(match.group(1)) if match else None


def _url_height(url):
    match = re.search(r"(\d{3,4})[pP](?:[._/?]|$)", str(url or ""))
    return int(match.group(1)) if match else None


def _first_url(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str) and item:
                return item
    return None


def _mobj_group(mobj, name):
    return mobj.group(name) if name in mobj.groupdict() else None


class XNXXIE(_BuiltinXNXXIE, plugin_name="local"):
    _VALID_URL = r"""(?x)
                    https?://
                        (?:
                            (?:[^/?#]+\.)?
                            (?:xnxx3?\.com|xnxx\.es|xnxx\.gold)
                            /(?:
                                video[-.]?(?P<id>[0-9a-z]+)(?:[/?#]|$)|
                                embedframe/(?P<id_2>[0-9a-z]+)
                            )
                        )
                    """
    _TESTS = [{
        "url": "https://www.xnxx.com/video-55awb78/skyrim_test_video",
        "info_dict": {
            "id": "55awb78",
            "ext": "mp4",
            "title": "Skyrim Test Video",
            "duration": 469,
            "age_limit": 18,
        },
        "params": {"skip_download": "m3u8"},
    }, {
        "url": "https://www.xnxx.com/embedframe/55awb78",
        "only_matching": True,
    }, {
        "url": "https://video.xnxx.com/video1135332/lida_naked_funny_actress_5_",
        "only_matching": True,
    }]

    def _extract_inline_formats(self, webpage, video_id, webpage_url):
        """Return formats declared directly on embed pages."""
        formats = []
        seen = set()

        candidates = [
            ("hls", _search(
                webpage,
                r"setVideoHLS\(\s*['\"](?P<value>[^'\"]+)['\"]")),
            ("http-low", _search(
                webpage,
                r"setVideoUrlLow\(\s*['\"](?P<value>[^'\"]+)['\"]")),
            ("http-high", _search(
                webpage,
                r"setVideoUrlHigh\(\s*['\"](?P<value>[^'\"]+)['\"]")),
            ("http", _search(
                webpage,
                r"(?<!Url)(?<!HLS)setVideoUrl\(\s*['\"](?P<value>[^'\"]+)['\"]")),
        ]

        for format_id, format_url in candidates:
            format_url = url_or_none(format_url)
            if not format_url or format_url in seen:
                continue
            seen.add(format_url)
            if determine_ext(format_url) == "m3u8":
                parsed = self._extract_m3u8_formats(
                    format_url, video_id, "mp4",
                    entry_protocol="m3u8_native", m3u8_id="hls",
                    fatal=False)
                for fmt in parsed:
                    fmt.setdefault("http_headers", {})["Referer"] = webpage_url
                formats.extend(parsed)
            else:
                formats.append({
                    "format_id": format_id,
                    "url": format_url,
                    "ext": determine_ext(format_url, "mp4"),
                    "height": _format_height(format_id) or _url_height(format_url),
                    "http_headers": {"Referer": webpage_url},
                })
        return formats

    def _extract_api_formats(self, webpage, video_id, webpage_url):
        """Ask the HTML5 player endpoint for the current stream URLs."""
        _numeric_id, encoded_id, cdn_id = _player_ids(webpage)
        if not encoded_id:
            return []

        endpoint = (
            f"{BASE}/html5player/getvideo/{encoded_id}"
            + (f"/{cdn_id}" if cdn_id else "")
        )
        data = self._download_json(
            endpoint, video_id,
            note="Downloading player stream URLs",
            headers={
                "Referer": webpage_url,
                "User-Agent": DESKTOP_UA,
            },
            fatal=False,
        )
        if not isinstance(data, dict) or data.get("exist") is False:
            return []

        formats = []
        seen = set()

        def add(format_id, value):
            format_url = url_or_none(_first_url(value))
            if not format_url or format_url in seen:
                return
            seen.add(format_url)
            if determine_ext(format_url) == "m3u8":
                parsed = self._extract_m3u8_formats(
                    format_url, video_id, "mp4",
                    entry_protocol="m3u8_native", m3u8_id=format_id,
                    fatal=False)
                for fmt in parsed:
                    fmt.setdefault("http_headers", {})["Referer"] = webpage_url
                formats.extend(parsed)
            else:
                formats.append({
                    "format_id": format_id,
                    "url": format_url,
                    "ext": determine_ext(format_url, "mp4"),
                    "height": _format_height(format_id) or _url_height(format_url),
                    "http_headers": {"Referer": webpage_url},
                })

        add("hls", data.get("hls"))
        add("http-high", data.get("mp4_high"))
        add("http-low", data.get("mp4_low"))

        for key, value in data.items():
            if key.startswith(("hls_", "mp4_")):
                add(key.replace("_", "-"), value)

        return formats

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = (
            _mobj_group(mobj, "id")
            or _mobj_group(mobj, "id_2")
            or _mobj_group(mobj, "id_3")
            or _mobj_group(mobj, "id_4")
        )
        webpage_url = f"{BASE}/video-{video_id}/x"

        webpage, urlh = self._download_webpage_handle(
            webpage_url, video_id,
            note="Downloading video page",
            headers={
                "Referer": f"{BASE}/",
                "User-Agent": DESKTOP_UA,
            })
        final_url = getattr(urlh, "url", None) or webpage_url

        ld = self._search_json_ld(webpage, video_id, default={}) or {}

        formats = self._extract_inline_formats(
            webpage, video_id, final_url)
        if not formats:
            formats = self._extract_api_formats(
                webpage, video_id, final_url)
        if not formats and url_or_none(ld.get("url")):
            formats.append({
                "format_id": "http",
                "url": ld["url"],
                "ext": determine_ext(ld["url"], "mp4"),
                "http_headers": {"Referer": final_url},
            })

        if not formats:
            raise ExtractorError(
                "No video formats found; XNXX may have changed its player "
                "payload or the video is unavailable in this region.",
                expected=True)

        conf = _js_object_after(
            webpage, r"window\.xv\.conf\s*=\s*")
        data = _obj(conf.get("data"))
        dyn = _obj(conf.get("dyn"))
        vmdata = _obj(dyn.get("vmdata"))
        player_meta = _player_meta(webpage)

        title = (
            ld.get("title")
            or dyn.get("video_title")
            or self._og_search_title(webpage, default=None)
        )
        title = clean_html(title) if title else None
        if not title:
            raise ExtractorError("Could not find scene title", expected=True)

        description = (
            ld.get("description")
            or self._og_search_description(webpage, default=None)
        )
        description = clean_html(description) if description else None

        thumbnails = []
        for value in (
                ld.get("thumbnailUrl"),
                ld.get("thumbnails"),
                self._og_search_thumbnail(webpage, default=None),
                _search(webpage, r"setThumbUrl169\(\s*['\"](?P<value>[^'\"]+)"),
                _search(webpage, r"setThumbUrl\(\s*['\"](?P<value>[^'\"]+)"),
                _search(webpage, r"setThumbSlideBig\(\s*['\"](?P<value>[^'\"]+)"),
        ):
            if isinstance(value, dict):
                value = value.get("url")
            if isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        item = item.get("url")
                    if item:
                        thumbnails.append(item)
            elif value:
                thumbnails.append(value)
        thumbnails = [
            thumb for thumb in _dedupe(thumbnails) if url_or_none(thumb)
        ]

        duration = int_or_none(ld.get("duration"))
        if duration is None:
            duration = parse_duration(ld.get("duration"))
        if duration is None:
            duration = parse_duration(
                self._og_search_property(
                    "duration", webpage, default=None))

        timestamp = int_or_none(ld.get("timestamp"))
        upload_date = None
        raw_date = str(ld.get("uploadDate") or "")
        date_match = re.match(r"(\d{4})-(\d{2})-(\d{2})", raw_date)
        if date_match:
            upload_date = "".join(date_match.groups())
        if timestamp is None and raw_date:
            timestamp = parse_iso8601(raw_date)
        if timestamp is not None and not upload_date:
            upload_date = time.strftime("%Y%m%d", time.gmtime(timestamp))

        view_count = int_or_none(ld.get("view_count"))
        if view_count is None:
            interaction = _obj(ld.get("interactionStatistic"))
            view_count = int_or_none(interaction.get("userInteractionCount"))
        if view_count is None:
            view_count = str_to_int(self._search_regex(
                r'id=["\']nb-views-number["\'][^>]*>([\d,.]+)',
                webpage, "view count", default=None))

        like_count = str_to_int(self._search_regex(
            r'class=["\'][^"\']*vote-action-good[^"\']*["\'][^>]*>'
            r'(?s:.*?)<span class=["\']value["\']>([\d,.]+)</span>',
            webpage, "like count", default=None))
        dislike_count = str_to_int(self._search_regex(
            r'class=["\'][^"\']*vote-action-bad[^"\']*["\'][^>]*>'
            r'(?s:.*?)<span class=["\']value["\']>([\d,.]+)</span>',
            webpage, "dislike count", default=None))
        comment_count = int_or_none(vmdata.get("pub_comments"))

        uploader = data.get("uploader") or dyn.get("uploader")
        raw_uploader_url = str_or_none(data.get("uploader_url"))
        uploader_url = (
            url_or_none(urljoin(BASE, raw_uploader_url))
            if raw_uploader_url else None
        )
        uploader_id = str_or_none(data.get("uploader_id"))
        if not uploader_id and uploader_url:
            uploader_id = urlsplit(uploader_url).path.rstrip("/").split("/")[-1]

        cast = []
        models = data.get("video_models")
        if isinstance(models, dict):
            models = list(models.values())
        for model in _list(models):
            if isinstance(model, dict):
                cast.append(model.get("name"))
        if not cast:
            cast = re.findall(
                r'<a[^>]+class=["\'][^"\']*\bis-pornstar\b[^"\']*["\'][^>]*>'
                r'(?s:(.*?))</a>', webpage)
            cast = [
                re.sub(r"<[^>]+>", "", item).strip()
                for item in cast
            ]
        cast = _dedupe(cast)

        tags = data.get("video_tags") or dyn.get("video_tags") or []
        if isinstance(tags, str):
            tags = [tag.strip() for tag in tags.split(",") if tag.strip()]
        tags = _dedupe(tags)

        categories = [
            item.strip()
            for item in str(player_meta.get("categories") or "").split(",")
            if item.strip()
        ]

        return {
            "id": video_id,
            "display_id": urlsplit(final_url).path.rstrip("/").split("/")[-1],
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
            "cast": cast,
            "categories": categories,
            "tags": tags,
            "view_count": view_count,
            "like_count": like_count,
            "dislike_count": dislike_count,
            "comment_count": comment_count,
            "age_limit": self._rta_search(webpage) or 18,
            "webpage_url": (
                self._og_search_property("url", webpage, default=None)
                or final_url
                or url
            ),
            "formats": formats,
            "_format_sort_fields": ("res", "tbr", "proto"),
        }


class XNXXEmbedIE(XNXXIE):
    """Handle embed frames and mirror domains the bundled regex misses.

    yt-dlp dispatches URLs through the bundled extractor's regex before a
    plugin override is consulted, so an override cannot add URL patterns such
    as ``/embedframe/<id>`` or ``xnxx.es``.  This sibling class does that and
    inherits the extraction logic.
    """

    PLUGIN_NAME = None
    IE_NAME = "XNXX (embed/mirror)"
    _TESTS = []
    _VALID_URL = r"""(?x)
                    https?://
                    (?:
                        (?:[^/?#]+\.)?
                        (?:xnxx\.es|xnxx\.gold)/
                        (?:
                            video[-.]?(?P<id>[0-9a-z]+)(?:[/?#]|$)|
                            embedframe/(?P<id_2>[0-9a-z]+)
                        )
                        |
                        (?:[^/?#]+\.)?
                        xnxx3?\.com/embedframe/(?P<id_3>[0-9a-z]+)
                        |
                        (?:[^/?#]+\.)?
                        xnxx3?\.com/video\.(?P<id_4>[0-9a-z]+)(?:[/?#]|$)
                    )
                    """

    @classmethod
    def ie_key(cls):
        # A distinct key is required or yt-dlp drops the class from the
        # extractor table as a duplicate of the XNXX override.
        return "XNXXEmbed"

"""yt-dlp extractor plugin for tnaflix.com (Youngtek tube aggregator).

TNAFlix scene pages carry their player metadata in a signed ``.fid`` XML
document. Older pages link that file directly in ``flashvars.config`` or a
hidden ``config`` input; newer pages only expose the ``vkey``/``nkey`` pair,
which addresses the same file on ``cdn-fck.tnaflix.com``.

The XML lists a default ``videoLink`` plus a ``quality`` block with one entry
per resolution, and a thumbnail timeline. Scene metadata (title, description,
uploader, categories, duration) comes from the watch page itself.
"""

from __future__ import annotations

import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    fix_xml_ampersands,
    float_or_none,
    int_or_none,
    parse_duration,
    str_to_int,
    unescapeHTML,
    url_or_none,
    xpath_text,
)

__all__ = ["TNAFlixIE"]


def _thumbnail_urls(flix_xml):
    """Return ``{url, width, height}`` thumbnail entries from config XML."""
    def get_child(elem, names):
        for name in names:
            child = elem.find(name)
            if child is not None:
                return child
        return None

    timeline = get_child(flix_xml, ["timeline", "rolloverBarImage"])
    if timeline is None:
        return []

    pattern_el = get_child(timeline, ["imagePattern", "pattern"])
    if pattern_el is None or not pattern_el.text:
        return []

    first_el = get_child(timeline, ["imageFirst", "first"])
    last_el = get_child(timeline, ["imageLast", "last"])
    if first_el is None or last_el is None:
        return []

    first_text, last_text = first_el.text or "", last_el.text or ""
    if not first_text.isdigit() or not last_text.isdigit():
        return []

    first, last = int(first_text), int(last_text)
    if first > last:
        return []

    width = int_or_none(xpath_text(timeline, "./imageWidth", "thumbnail width"))
    height = int_or_none(
        xpath_text(timeline, "./imageHeight", "thumbnail height"))

    return [{
        "url": pattern_el.text.replace("#", str(index)),
        "width": width,
        "height": height,
    } for index in range(first, last + 1)]


_VIDEO_BLOCK_RE = re.compile(
    r"<video\b[^>]*\bid=[\"']video-player[\"'][^>]*>(.*?)</video>",
    re.S | re.I)
_SOURCE_RE = re.compile(
    r"<source\b[^>]*\bsrc=[\"'](?P<src>[^\"']+)[\"'][^>]*>", re.I)
_SIZE_RE = re.compile(r"\bsize=[\"'](?P<size>\d+)[\"']", re.I)
_TYPE_RE = re.compile(r"\btype=[\"']video/(?P<ext>[\w]+)[\"']", re.I)
_TITLE_SUFFIX_RE = re.compile(
    r"\s+-\s+(?:Tnaflix\.com|TNAFlix(?: Porn Videos|\.com)?)\s*$", re.I)


def _clean_title(value):
    """Strip the site suffix from a ``<title>``/OpenGraph title."""
    title = str(value or "").strip()
    return _TITLE_SUFFIX_RE.sub("", title) or None


def _page_source_formats(webpage):
    """Return formats from the modern in-page ``<video>`` element.

    Current scene pages embed the signed MP4 qualities directly as
    ``<source src="..." size="720" type="video/mp4">`` children.
    """
    block = _VIDEO_BLOCK_RE.search(webpage or "")
    if not block:
        return []
    formats = []
    for match in _SOURCE_RE.finditer(block.group(1)):
        src = unescapeHTML(match.group("src"))
        if not src:
            continue
        size_match = _SIZE_RE.search(match.group(0))
        type_match = _TYPE_RE.search(match.group(0))
        height = int_or_none(
            size_match.group("size") if size_match else None)
        formats.append({
            "url": src,
            "format_id": f"{height}p" if height else None,
            "height": height,
            "ext": type_match.group("ext") if type_match else "mp4",
        })
    return formats


def _config_url(webpage, inputs, host, video_id):
    """Return ``(config_url, query)`` for a scene page.

    ``config_url`` is ``None`` when the page exposes no usable player config.
    """
    cfg_url = None
    match = re.search(
        r'flashvars\.config\s*=\s*escape\("(?P<url>[^"]+)"', webpage)
    if not match:
        match = re.search(
            r'<input[^>]+name="config\d?" value="(?P<url>[^"]+)"', webpage)
    if not match:
        match = re.search(
            r'config\s*=\s*(["\'])(?P<url>(?:https?:)?//(?:(?!\1).)+)\1',
            webpage)
    if match:
        cfg_url = match.group("url")
    if not cfg_url:
        cfg_url = inputs.get("config")

    query = {}
    if not cfg_url and inputs.get("vkey") and inputs.get("nkey"):
        cfg_url = (
            f"https://cdn-fck.{host}.com/{host}/{inputs['vkey']}.fid")
        query.update({
            "key": inputs["nkey"],
            "VID": video_id,
            "premium": "1",
            "vip": "1",
            "alpha": "",
        })
    return cfg_url, query


class _TNAFlixNetworkBaseIE(InfoExtractor):
    _HOST = "tnaflix"
    _TITLE_REGEX = r'<input[^>]+name="title" value="([^"]+)"'
    _DESCRIPTION_REGEX = r'<input[^>]+name="description" value="([^"]+)"'
    _UPLOADER_REGEX = r'<input[^>]+name="username" value="([^"]+)"'
    _VIEW_COUNT_REGEX = None
    _COMMENT_COUNT_REGEX = None
    _AVERAGE_RATING_REGEX = None
    _CATEGORIES_REGEX = (
        r'<li[^>]*>\s*<span[^>]+class="infoTitle"[^>]*>Categories:</span>\s*'
        r'<span[^>]+class="listView"[^>]*>(.+?)</span>\s*</li>')

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        groups = mobj.groupdict()
        video_id = groups.get("id") or groups.get("embed_id")
        host = groups.get("host") or self._HOST

        # player.tnaflix.com/video/<id> redirects to the canonical watch page.
        if not groups.get("id"):
            return self.url_result(
                f"https://www.tnaflix.com/category/{video_id}/video{video_id}",
                self.ie_key())

        display_id = groups.get("display_id") or video_id
        webpage = self._download_webpage(url, display_id)
        json_ld = self._search_json_ld(webpage, display_id, default={})

        formats = []
        for fmt in _page_source_formats(webpage):
            fmt["http_headers"] = {"Referer": url}
            formats.append(fmt)

        thumbnails = []
        legacy_thumbnails = []

        if not formats:
            # Older pages only expose a signed .fid XML document.
            inputs = self._hidden_inputs(webpage)
            cfg_url, query = _config_url(webpage, inputs, host, video_id)
            if cfg_url:
                cfg_url = self._proto_relative_url(cfg_url, "https:")
                cfg_xml = self._download_xml(
                    cfg_url, display_id, "Downloading metadata",
                    transform_source=fix_xml_ampersands,
                    headers={"Referer": url}, query=query)

                video_link = cfg_xml.find("./videoLink")
                if video_link is not None and video_link.text:
                    formats.append({
                        "url": unescapeHTML(video_link.text),
                        "ext": xpath_text(
                            cfg_xml, "./videoConfig/type", "type",
                            default="flv"),
                    })

                for item in cfg_xml.findall("./quality/item"):
                    quality_link = item.find("./videoLink")
                    if quality_link is None or not quality_link.text:
                        continue
                    res = item.find("res")
                    format_id = None if res is None else res.text
                    height = int_or_none(self._search_regex(
                        r"^(\d+)[pP]", format_id, "height", default=None))
                    formats.append({
                        "url": self._proto_relative_url(
                            unescapeHTML(quality_link.text), "https:"),
                        "format_id": format_id,
                        "height": height,
                    })

                for thumb in _thumbnail_urls(cfg_xml):
                    thumb["url"] = self._proto_relative_url(
                        thumb["url"], "https:")
                    legacy_thumbnails.append(thumb)
                start_thumb = xpath_text(
                    cfg_xml, "./startThumb", "thumbnail", default=None)
                if start_thumb:
                    legacy_thumbnails.append({
                        "url": self._proto_relative_url(
                            start_thumb, "https:"),
                    })

        if not formats:
            raise ExtractorError(
                "Unable to extract the player configuration", expected=True)

        seen = set()
        for thumb in [
            json_ld.get("thumbnail"),
            self._og_search_thumbnail(webpage, default=None),
            *legacy_thumbnails,
        ]:
            thumb_url = url_or_none(
                thumb.get("url") if isinstance(thumb, dict) else thumb)
            if thumb_url and thumb_url not in seen:
                seen.add(thumb_url)
                thumbnails.append(thumb if isinstance(thumb, dict) else {
                    "url": thumb_url,
                })

        def extract_field(pattern, name):
            if not pattern:
                return None
            return self._html_search_regex(
                pattern, webpage, name, default=None)

        title = (
            _clean_title(json_ld.get("title"))
            or _clean_title(extract_field(self._TITLE_REGEX, "title"))
            or _clean_title(self._og_search_title(webpage, default=None))
            or _clean_title(self._html_extract_title(webpage, default=None))
        )

        duration = json_ld.get("duration")
        if not isinstance(duration, int):
            duration = parse_duration(duration)
        duration = duration or parse_duration(self._html_search_meta(
            "duration", webpage, "duration", default=None))

        return {
            "id": video_id,
            "display_id": display_id,
            "title": title,
            "description": (
                json_ld.get("description")
                or extract_field(self._DESCRIPTION_REGEX, "description")),
            "thumbnails": thumbnails or None,
            "duration": duration,
            "age_limit": self._rta_search(webpage) or 18,
            "uploader": extract_field(self._UPLOADER_REGEX, "uploader"),
            "view_count": str_to_int(
                extract_field(self._VIEW_COUNT_REGEX, "view count")),
            "comment_count": str_to_int(
                extract_field(self._COMMENT_COUNT_REGEX, "comment count")),
            "average_rating": float_or_none(
                extract_field(self._AVERAGE_RATING_REGEX, "average rating")),
            "categories": list(map(
                str.strip,
                (extract_field(self._CATEGORIES_REGEX, "categories") or "")
                .split(","))),
            "formats": formats,
        }


class TNAFlixIE(_TNAFlixNetworkBaseIE):
    _VALID_URL = (
        r"https?://(?:www\.)?(?:player\.)?tnaflix\.com/"
        r"(?:(?:[^/]+)/(?P<display_id>[^/]+)/video(?P<id>\d+)"
        r"|video/(?P<embed_id>\d+))"
    )
    _TITLE_REGEX = (
        r"<title>(.+?) - (?i:Tnaflix\.com|TNAFlix Porn Videos|"
        r"TNAFlix\.com)</title>")

    _TESTS = [
        {
            "url": (
                "https://www.tnaflix.com/teen-porn/Educational-xxx-video/"
                "video6538"),
            "info_dict": {
                "id": "6538",
                "display_id": "Educational-xxx-video",
                "ext": "mp4",
                "title": "Educational xxx video (G Spot)",
                "duration": 164,
                "age_limit": 18,
                "uploader": "bobwhite39",
                "categories": list,
            },
            "params": {"skip_download": True},
        },
        {
            "url": (
                "http://www.tnaflix.com/porn-stars/"
                "Carmella-Decesare-striptease/video553878"),
            "only_matching": True,
        },
        {
            "url": "https://player.tnaflix.com/video/6538",
            "only_matching": True,
        },
    ]

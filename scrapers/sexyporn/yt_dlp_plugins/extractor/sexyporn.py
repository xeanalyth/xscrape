"""yt-dlp extractor plugin for sxyprn.com (SexyPorn).

Post pages are server-rendered blog-style entries at
``https://sxyprn.com/post/<id>.html``.  The page keeps the playable MP4 path
in a hidden ``.vidsnfo`` span, obfuscated by the site's small JavaScript
helper: one path segment is shifted by the digit sums of two other segments,
and a Base64 token is built from those sums plus the page host.  Decoding it
produces a ``/cdn8/.../*.vid`` URL that redirects to a direct MP4 on the
``trafficdeposit.com`` CDN.
"""

from __future__ import annotations

import base64
import json
import re
from html import unescape
from urllib.parse import unquote_plus, urljoin, urlsplit

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    int_or_none,
    parse_duration,
    url_or_none,
)

__all__ = ["SexyPornIE"]

_ATTR_RE = re.compile(
    r"""([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*"""
    r"""(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))""",
)
_HASHTAG_RE = re.compile(r"\s*#\S+")
_DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def _parse_attrs(tag):
    attrs = {}
    for match in _ATTR_RE.finditer(tag or ""):
        value = match.group(2)
        if value is None:
            value = match.group(3)
        if value is None:
            value = match.group(4)
        attrs[match.group(1).lower()] = unescape(value or "")
    return attrs


def _elements_with_class(fragment, tag, class_name):
    """Return ``(attrs, inner_html)`` for elements carrying *class_name*."""
    pattern = re.compile(
        rf"<{re.escape(tag)}\b[^>]*>(.*?)</{re.escape(tag)}\s*>",
        re.IGNORECASE | re.DOTALL,
    )
    items = []
    for match in pattern.finditer(fragment or ""):
        attrs = _parse_attrs(match.group(0).split(">", 1)[0] + ">")
        if class_name in (attrs.get("class") or "").split():
            items.append((attrs, match.group(1)))
    return items


def _clean_text(value):
    text = unescape(str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _clean_title(value):
    title = _clean_text(value)
    stripped = _HASHTAG_RE.sub("", title).strip()
    return stripped or title


def _upload_date(value):
    match = _DATE_RE.search(str(value or ""))
    return "".join(match.groups()) if match else None


def _digit_sum(value):
    return sum(int(char) for char in re.sub(r"[^0-9]", "", str(value or "")))


def _token(first, host, second):
    raw = f"{first}-{host}-{second}".encode()
    return (
        base64.b64encode(raw)
        .decode()
        .replace("+", "-")
        .replace("/", "_")
        .replace("=", ".")
    )


def _decode_video_path(path, host="sxyprn.com"):
    """Decode a ``vidsnfo`` ``/cdn/.../*.vid`` path into its ``/cdn8/...`` form."""
    parts = str(path or "").strip().split("/")
    if len(parts) < 8 or not parts[1]:
        return None
    first = _digit_sum(parts[6])
    second = _digit_sum(parts[7])
    try:
        shifted = str(int(parts[5]) - first - second)
    except ValueError:
        return None
    parts[1] = f"{parts[1]}8/{_token(first, host, second)}"
    parts[5] = shifted
    return "/" + "/".join(parts[1:])


def _absolute_url(value, base="https://sxyprn.com/"):
    value = unescape(str(value or "")).strip()
    if not value:
        return None
    if value.startswith("//"):
        value = "https:" + value
    return url_or_none(urljoin(base, value))


def _microdata(webpage):
    result = {}
    for match in re.finditer(r"<meta\b[^>]*>", webpage or "", re.IGNORECASE):
        attrs = _parse_attrs(match.group(0))
        item = (attrs.get("itemprop") or "").strip()
        if item and item not in result:
            result[item] = attrs.get("content") or ""
    return result


def _vnfo_path(webpage, video_id):
    for match in re.finditer(r"<span\b[^>]*>", webpage or "", re.IGNORECASE):
        attrs = _parse_attrs(match.group(0))
        if "vidsnfo" not in (attrs.get("class") or "").split():
            continue
        raw = attrs.get("data-vnfo")
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        path = data.get(video_id)
        if not isinstance(path, str):
            path = next(
                (value for value in data.values() if isinstance(value, str)),
                None,
            )
        if path:
            return path
    return None


def _uploader_from_post(webpage, video_id):
    for match in re.finditer(r"<div\b[^>]*>", webpage or "", re.IGNORECASE):
        attrs = _parse_attrs(match.group(0))
        if "pes_author_div" not in (attrs.get("class") or "").split():
            continue
        if attrs.get("data-postid") != video_id:
            continue
        chunk = webpage[match.end():match.end() + 1000]
        name_match = re.search(
            r"<span\b[^>]*\bclass=[\"']a_name[\"'][^>]*>(.*?)</span>",
            chunk,
            re.IGNORECASE | re.DOTALL,
        )
        if name_match:
            return _clean_text(name_match.group(1))
    return None


def _info_metrics(webpage):
    match = re.search(
        r"Video Info\s*(?:->|&gt;)(.*?)</div>",
        webpage or "",
        re.IGNORECASE | re.DOTALL,
    )
    info_html = match.group(1) if match else ""
    resolution = re.search(
        r"resolution:\s*<b>(.*?)</b>\s*(\d{2,4})",
        info_html,
        re.IGNORECASE | re.DOTALL,
    )
    bitrate = re.search(
        r"bitrate:\s*<b>(\d+)</b>",
        info_html,
        re.IGNORECASE,
    )
    duration = re.search(
        r"duration:\s*<b>(.*?)</b>",
        info_html,
        re.IGNORECASE | re.DOTALL,
    )
    label = _clean_text(resolution.group(1)) if resolution else None
    height = int_or_none(resolution.group(2)) if resolution else None
    return {
        "duration": parse_duration(_clean_text(duration.group(1)))
        if duration else None,
        "height": height,
        "format_note": (
            f"{label} {height}p" if label and height else label or None
        ),
        "tbr": int_or_none(bitrate.group(1)) if bitrate else None,
    }


def _video_element_attrs(post_html):
    for match in re.finditer(r"<video\b[^>]*>", post_html or "", re.IGNORECASE):
        attrs = _parse_attrs(match.group(0))
        if attrs.get("id") == "player_el" or "player_el" in (attrs.get("class") or "").split():
            return attrs
    return {}


def _list_values(items, attr=None):
    values = []
    seen = set()
    for attrs, inner_html in items:
        value = None
        if attr:
            raw = attrs.get(attr)
            if raw:
                value = unquote_plus(raw) if attr == "data-subkey" else raw
        if not value:
            value = _clean_text(inner_html).lstrip("#")
        value = _clean_text(value)
        if not value:
            continue
        key = value.casefold()
        if key not in seen:
            seen.add(key)
            values.append(value)
    return values


class SexyPornIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?sxyprn\.com/post/"
        r"(?P<id>[0-9a-fA-F]+)\.html(?:[?#].*)?$"
    )
    _TESTS = [{
        "url": "https://sxyprn.com/post/6b2d069bca5d2.html",
        "info_dict": {
            "id": "6b2d069bca5d2",
            "title": (
                "New JacquieEtMichelTV Kataliina 24 Years Old A Scorching "
                "Christmas (24-12-2026)"
            ),
            "ext": "mp4",
            "duration": 1920,
            "upload_date": "20261224",
            "age_limit": 18,
        },
        "params": {"skip_download": True},
    }, {
        "url": (
            "https://sxyprn.com/post/6b2d069bca5d2.html"
            "?sk=Alice-XO&so=30&ss=latest"
        ),
        "only_matching": True,
    }, {
        "url": "https://www.sxyprn.com/post/652ffe55f1ae2.html",
        "only_matching": True,
    }]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        host = (urlsplit(url).hostname or "sxyprn.com").lower()
        webpage = self._download_webpage(url, video_id)

        h1s = re.findall(
            r"<h1\b[^>]*>(.*?)</h1>",
            webpage,
            re.IGNORECASE | re.DOTALL,
        )
        title_html = h1s[0] if h1s else ""
        meta = _microdata(webpage)

        raw_title = (
            meta.get("name")
            or (h1s[0] if h1s else None)
            or self._og_search_title(webpage, default=None)
        )
        title = _clean_title(raw_title) or f"SexyPorn video {video_id}"

        description = _clean_text(meta.get("description"))
        if description.casefold().startswith("free blog video:"):
            description = description[len("free blog video:"):].strip()
        description = _clean_title(description) or None
        if description and description.casefold() == title.casefold():
            description = None

        duration = parse_duration(meta.get("duration"))
        metrics = _info_metrics(webpage)
        if duration is None:
            duration = metrics["duration"]

        upload_date = _upload_date(meta.get("uploadDate"))

        thumbnail = _absolute_url(
            meta.get("thumbnailUrl")
            or _video_element_attrs(webpage).get("poster")
        )

        raw_path = _vnfo_path(webpage, video_id)
        video_attrs = _video_element_attrs(webpage)
        format_url = None
        if raw_path:
            decoded = _decode_video_path(raw_path, host)
            if decoded:
                format_url = f"https://{host}{decoded}"
        if not format_url:
            direct = _absolute_url(
                video_attrs.get("src"),
                base=f"https://{host}/",
            )
            if direct:
                format_url = direct
        if not format_url:
            raise ExtractorError(
                "No downloadable video source was found on this post",
                expected=True,
            )

        tags = [
            _clean_text(value).lstrip("#")
            for value in _list_values(
                _elements_with_class(title_html, "a", "hash_link"),
                attr="label",
            )
        ]
        tags = [tag for tag in tags if tag]
        tags = list(dict.fromkeys(tags))

        cast = _list_values(
            _elements_with_class(title_html, "a", "ps_link"),
            attr="data-subkey",
        )
        studio = _list_values(
            _elements_with_class(title_html, "b", "sub_cat_s"),
            attr="data-subkey",
        )
        uploader = studio[0] if studio else None
        author = _uploader_from_post(webpage, video_id)
        if not uploader:
            uploader = author

        filesize = int_or_none(video_attrs.get("data-mgfs"))
        format_info = {
            "url": format_url,
            "format_id": "source",
            "ext": "mp4",
            "height": metrics["height"],
            "tbr": metrics["tbr"],
            "filesize": filesize,
            "http_headers": {"Referer": f"https://{host}/"},
        }
        if metrics["format_note"]:
            format_info["format_note"] = metrics["format_note"]

        info = {
            "id": video_id,
            "title": title,
            "description": description,
            "duration": duration,
            "upload_date": upload_date,
            "thumbnail": thumbnail,
            "formats": [format_info],
            "tags": tags or None,
            "cast": cast or None,
            "uploader": uploader,
            "age_limit": 18,
            "webpage_url": f"https://{host}/post/{video_id}.html",
        }
        return info

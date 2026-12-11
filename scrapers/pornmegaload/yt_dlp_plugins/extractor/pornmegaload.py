"""yt-dlp extractor for the Porn Mega Load (Score Group) network.

The network's tour pages expose the free trailer as schema.org ``VideoObject``
``contentUrl`` sources, plus the usual scene metadata.  The sites sit behind a
small JavaScript cookie challenge (``tsg_verified``); the extractor sends that
cookie directly, which is all the challenge sets.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/pornmegaload
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/pornmegaload/yt_dlp_plugins
"""

from __future__ import annotations

import html
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    parse_resolution,
    urljoin,
)

__all__ = ["PornMegaloadIE"]

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

DOMAINS = (
    "pornmegaload.com",
    "scoreland.com",
    "scoreland2.com",
    "scoreclassics.com",
    "scorevideos.com",
    "18eighteen.com",
    "40somethingmag.com",
    "50plusmilfs.com",
    "60plusmilfs.com",
    "analqts.com",
    "bootyliciousmag.com",
    "legsex.com",
    "naughtymag.com",
    "xlgirls.com",
)

_HOSTS = "|".join(re.escape(domain) for domain in DOMAINS)
_NON_SCENE = (
    "porn-models|male-performer|teen-babes|big-boob-models|models|browse|"
    "videos-tag|updates-tag|site-categories|site-map|search-es"
)

STUDIO_NAMES = {
    "pornmegaload": "Porn Mega Load",
    "scoreland": "Scoreland",
    "scoreland2": "Scoreland 2",
    "scoreclassics": "Score Classics",
    "scorevideos": "Score Videos",
    "18eighteen": "18 Eighteen",
    "40somethingmag": "40 Something Mag",
    "50plusmilfs": "50 Plus MILFs",
    "60plusmilfs": "60 Plus MILFs",
    "analqts": "Anal QTs",
    "bootyliciousmag": "Bootylicious Mag",
    "legsex": "Leg Sex",
    "naughtymag": "Naughty Mag",
    "xlgirls": "XL Girls",
}


def _clean_text(value):
    if value is None:
        return None
    text = re.sub(r"(?is)<br\s*/?>", "\n", str(value))
    text = re.sub(r"(?is)</p\s*>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip() or None


def _attr(tag, name):
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag, re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _parse_duration(value):
    if value is None or value == "":
        return None
    text = _clean_text(value)
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    if ":" in text:
        numbers = []
        for part in text.split(":"):
            digits = re.search(r"\d+", part)
            if not digits:
                return None
            numbers.append(int(digits.group(0)))
        total = 0
        for number in numbers:
            total = total * 60 + number
        return total or None
    units = {
        "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
        "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
        "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
    }
    parts = re.findall(
        r"(\d+(?:\.\d+)?)\s*"
        r"(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b",
        text,
        re.I,
    )
    if parts:
        return int(sum(
            float(amount) * units[unit.lower()] for amount, unit in parts)) or None
    return None


def _upload_date(value):
    if not value:
        return None
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", str(value))
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}{int(month):02d}{int(day):02d}"


def _split_list(value):
    if isinstance(value, str):
        raw = re.split(r",", value)
    elif isinstance(value, (list, tuple)):
        raw = list(value)
    else:
        raw = []
    names = []
    seen = set()
    for item in raw:
        name = _clean_text(item)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            names.append(name)
    return names


def _absolute_url(base, value):
    value = str(value or "").strip()
    if not value:
        return None
    if value.startswith("//"):
        scheme = urllib.parse.urlparse(base).scheme or "https"
        value = f"{scheme}:{value}"
    return urljoin(base, value)


def _meta(webpage, name):
    wanted = name.casefold()
    for tag in re.findall(r"<meta\b[^>]*>", webpage, re.I | re.S):
        tag_name = (_attr(tag, "name") or _attr(tag, "property") or "").casefold()
        if tag_name == wanted:
            return _attr(tag, "content")
    return None


def _canonical_url(webpage, fallback):
    for tag in re.findall(r"<link\b[^>]*>", webpage, re.I | re.S):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return _absolute_url(fallback, href) or fallback
    return fallback


def _scene_title(webpage):
    value = re.search(
        r'<h1[^>]*itemprop=["\']headline["\'][^>]*>(.*?)</h1>',
        webpage,
        re.S | re.I,
    )
    if value:
        return _clean_text(value.group(1))
    for match in re.finditer(r"<h1\b[^>]*>(.*?)</h1>", webpage, re.S | re.I):
        title = _clean_text(match.group(1))
        if title and "watch our videos" not in title.casefold():
            return title
    return _clean_text(_meta(webpage, "og:title"))


def _scene_stat(webpage, label):
    match = re.search(
        rf'<span class="label">\s*{re.escape(label)}:\s*</span>\s*'
        rf'<span class="value">\s*(.*?)\s*</span>',
        webpage,
        re.S | re.I,
    )
    return _clean_text(match.group(1)) if match else None


def _scene_details(webpage):
    candidates = []
    for tag in re.findall(r"<meta\b[^>]*>", webpage, re.I | re.S):
        if (_attr(tag, "itemprop") or "").casefold() != "description":
            continue
        value = _attr(tag, "content")
        if value:
            candidates.append(value)
    if candidates:
        return _clean_text(max(candidates, key=len))
    return _clean_text(_meta(webpage, "og:description"))


def _scene_formats(webpage, page_url):
    formats = []
    seen = set()
    for tag in re.findall(r"<source\b[^>]*>", webpage, re.I | re.S):
        if "contenturl" not in tag.casefold():
            continue
        src = _attr(tag, "src")
        if not src:
            continue
        format_url = _absolute_url(page_url, src)
        if not format_url or format_url in seen:
            continue
        if determine_ext(format_url) not in ("mp4", "webm", "m3u8"):
            continue
        seen.add(format_url)

        label = _clean_text(_attr(tag, "label") or _attr(tag, "title"))
        resolution = parse_resolution(label) or parse_resolution(format_url)
        height = resolution.get("height")
        if not height:
            height = int(_attr(tag, "res") or 0) or None
        ext = determine_ext(format_url) or "mp4"
        fmt = {
            "url": format_url,
            "format_id": label or (f"{height}p" if height else "trailer"),
            "ext": ext,
            "http_headers": {"Referer": page_url},
        }
        if height:
            fmt["height"] = height
        formats.append(fmt)
    return formats


class PornMegaloadIE(InfoExtractor):
    IE_NAME = "pornmegaload"
    _VALID_URL = (
        rf"https?://(?:www\.)?(?:{_HOSTS})/"
        rf"(?!(?:{_NON_SCENE})/)"
        rf"[^/?#]+/[^/?#]+/(?P<id>\d+)/?(?:[?#].*)?$"
    )
    _TESTS = [
        {
            "url": (
                "https://www.pornmegaload.com/hd-porn-scenes/"
                "Blu-Diamond/53895/"
            ),
            "info_dict": {
                "id": "53895",
                "title": "Big Texas Anal",
                "ext": "mp4",
                "duration": 1400,
                "upload_date": "20261123",
                "age_limit": 18,
                "uploader": "Bootylicious Mag",
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://www.18eighteen.com/xxx-teen-videos/example/39152/",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(
            url,
            video_id,
            note="Downloading scene page",
            headers={
                "User-Agent": USER_AGENT,
                "Cookie": "tsg_verified=true",
            },
        )

        page_url = _canonical_url(webpage, url)
        title = _scene_title(webpage)
        if not title:
            raise ExtractorError("Unable to extract scene title", expected=True)

        formats = _scene_formats(webpage, page_url)
        if not formats:
            raise ExtractorError(
                "No free trailer found on the scene page", expected=True)

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": page_url,
        }

        thumbnail = _meta(webpage, "image")
        if not thumbnail:
            for tag in re.findall(r"<meta\b[^>]*>", webpage, re.I | re.S):
                if (_attr(tag, "itemprop") or "").casefold() == "image":
                    thumbnail = _attr(tag, "content")
                    break
        if thumbnail:
            info["thumbnail"] = _absolute_url(page_url, thumbnail)

        duration = _parse_duration(_scene_stat(webpage, "Duration"))
        if duration:
            info["duration"] = duration

        upload_date = None
        for value in (
            _scene_stat(webpage, "Date"),
            _meta(webpage, "video:release_date"),
            _meta(webpage, "og:video:release_date"),
            _attr((_find_by_itemprop(webpage, "uploadDate") or ""), "content"),
        ):
            upload_date = _upload_date(value)
            if upload_date:
                break
        if upload_date:
            info["upload_date"] = upload_date

        description = _scene_details(webpage)
        if description:
            info["description"] = description

        cast = []
        featuring = re.search(
            r'Featuring:\s*</span>\s*<span class="value">(.*?)</span>',
            webpage,
            re.S | re.I,
        )
        if featuring:
            for match in re.finditer(
                    r"<a\b([^>]*)>(.*?)</a>",
                    featuring.group(1),
                    re.S | re.I,
            ):
                name = _clean_text(match.group(2))
                if name and name.casefold() != "and":
                    cast.append(name)
        if cast:
            info["cast"] = cast

        tags = []
        for match in re.finditer(
                r'<a\b[^>]*href="[^"]*/(?:updates-tag|videos-tag)/[^"]*"'
                r"[^>]*>(.*?)</a>",
                webpage,
                re.S | re.I,
        ):
            name = _clean_text(match.group(1))
            if name and name.casefold() not in {"4k porn"}:
                tags.append(name)
        if tags:
            info["tags"] = list(dict.fromkeys(tags))

        studio = None
        match = re.search(
            r"scoreuniverse\.com/([^/]+)/(?:scenes|gallys)/", webpage, re.I)
        if match:
            slug = match.group(1)
            studio = STUDIO_NAMES.get(slug.casefold(), slug.replace("-", " ").title())
        if not studio:
            match = re.search(r"/from-([a-z0-9-]+)\.(?:gif|png|jpg)", webpage, re.I)
            if match:
                slug = match.group(1)
                studio = STUDIO_NAMES.get(
                    slug.casefold(), slug.replace("-", " ").title())
        if studio:
            info["uploader"] = studio
        return info


def _find_by_itemprop(webpage, prop):
    for tag in re.findall(r"<meta\b[^>]*>", webpage, re.I | re.S):
        if (_attr(tag, "itemprop") or "").casefold() == prop.casefold():
            return tag
    return None

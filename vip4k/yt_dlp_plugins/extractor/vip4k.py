"""yt-dlp extractor for the VIP4K network.

VIP4K is a family of tour sites that share one video catalogue.  Each member
site uses one of several server-rendered templates but always exposes the free
trailer under ``#player-rmp`` (or a short preview for members-only pages) and
scene metadata in a predictable set of class names.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/vip4k
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/vip4k/yt_dlp_plugins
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

__all__ = ["Vip4kIE"]

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

SITE_NAMES = {
    "vip4k.com": "VIP4K",
    "black4k.com": "Black4K",
    "bride4k.com": "Bride4K",
    "bufu.xxx": "Bufu",
    "cuck4k.com": "Cuck4K",
    "daddy4k.com": "Daddy4K",
    "debt4k.com": "Debt4K",
    "dyke4k.com": "Dyke4K",
    "fist4k.com": "Fist4K",
    "hunt4k.com": "Hunt4K",
    "ignore4k.com": "Ignore4K",
    "loan4k.com": "Loan4K",
    "mature4k.com": "Mature4K",
    "mommy4k.com": "Mommy4K",
    "noir4k.com": "Noir4K",
    "old4k.com": "Old4K",
    "pie4k.com": "Pie4K",
    "pinhole.xxx": "Pinhole",
    "rim4k.com": "Rim4K",
    "serve4k.com": "Serve4K",
    "shame4k.com": "Shame4K",
    "sis.porn": "Sis.Porn",
    "stuck4k.com": "Stuck4K",
    "swap4k.com": "Swap4K",
    "tutor4k.com": "Tutor4K",
}

_HOSTS = "|".join(re.escape(domain) for domain in SITE_NAMES)


def _clean_text(value):
    if value is None:
        return None
    text = re.sub(r"(?is)<br\s*/?>", "\n", str(value))
    text = re.sub(r"(?is)</p\s*>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip() or None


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


def _canonical_url(webpage, fallback):
    for tag in re.findall(r"<link\b[^>]*>", webpage, re.I | re.S):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return _absolute_url(fallback, href) or fallback
    return fallback


def _scene_title(webpage):
    for pattern in (
        r'<h1[^>]*class="[^"]*(?:player-description__title|video-full__title|'
        r'video-details__title|player__title|player-item__title)[^"]*"'
        r"[^>]*>(.*?)</h1>",
        r'<div[^>]*class="[^"]*(?:player-info__title|player-item__title)'
        r'[^"]*"[^>]*>(.*?)</div>',
    ):
        match = re.search(pattern, webpage, re.S | re.I)
        if match:
            title = _clean_text(match.group(1))
            if title:
                return title

    match = re.search(r"(?is)<title\b[^>]*>(.*?)</title>", webpage)
    if match:
        title = _clean_text(match.group(1))
        stripped = re.match(
            r"^.*?(?:\.com|\.xxx|\.porn)\s*[|:\-]\s*(.+)$", title or "", re.I)
        if stripped:
            title = _clean_text(stripped.group(1))
        if title and title.casefold() != "get full access now":
            return title
    return None


def _scene_date(webpage):
    for value in re.findall(
            r'<span class="player-additional__text">\s*([^<]+)\s*</span>',
            webpage,
            re.I,
    ):
        date = _upload_date(value)
        if date:
            return date
    for pattern in (
        r'itemprop=["\'](?:datePublished|uploadDate)["\'][^>]*content=["\']([^"\']+)',
        r'(?:datePublished|uploadDate)["\']?\s*:\s*["\']([^"\']+)',
    ):
        match = re.search(pattern, webpage, re.I)
        if match:
            date = _upload_date(match.group(1))
            if date:
                return date
    return None


def _scene_duration(webpage):
    for block in re.findall(
            r'<li[^>]*class="[^"]*item-info__item[^"]*"[^>]*>(.*?)</li>',
            webpage,
            re.S | re.I,
    ):
        if re.search(r"(?:ico-?clock|video-duration)", block, re.I):
            match = re.search(
                r'class="item-info__text"[^>]*>(.*?)</div>', block, re.S)
            if match:
                duration = _parse_duration(match.group(1))
                if duration:
                    return duration

    for match in re.finditer(
            r'class="[^"]*video-info-item--(?:full-)?duration[^"]*"',
            webpage,
            re.I,
    ):
        window = webpage[match.end():match.end() + 1200]
        value = re.search(
            r'class="video-info-item__value"[^>]*>(.*?)</span>', window, re.S)
        if value:
            duration = _parse_duration(value.group(1))
            if duration:
                return duration
    return None


def _scene_details(webpage):
    for pattern in (
        r'<div class="player-description__text"[^>]*>(.*?)</div>',
        r'<div class="player-info__text"[^>]*>(.*?)</div>',
        r'<div class="video-full__desc"[^>]*>(.*?)</div>',
        r'<div class="video-details__text-wr"[^>]*>(.*?)</div>',
        r'<div class="episode-about__desc"[^>]*>(.*?)</div>',
        r'<div class="player-item__text[^"]*"[^>]*>(.*?)</div>',
    ):
        match = re.search(pattern, webpage, re.S | re.I)
        if match:
            details = _clean_text(match.group(1))
            if details:
                details = re.sub(
                    r"\s*(?:Show more|Hide More|Read more)\s*\u00bb?",
                    " ",
                    details,
                ).strip()
                return details or None
    return None


def _scene_image(webpage, page_url):
    match = re.search(r'id="player-rmp"[^>]*data-poster="([^"]+)"', webpage)
    if match:
        return _absolute_url(page_url, match.group(1))
    for tag in re.findall(r"<img\b[^>]*>", webpage, re.I | re.S):
        if "player-item__inner" not in tag.casefold():
            continue
        value = _attr(tag, "data-src") or _attr(tag, "src")
        url = _absolute_url(page_url, value)
        if url:
            return url
    match = re.search(
        r'<img[^>]*(?:src|data-src)="([^"]*(?:/content/sets/|/albums/)'
        r'[^"]+\.(?:jpe?g|png|webp))"',
        webpage,
    )
    return _absolute_url(page_url, match.group(1)) if match else None


def _scene_models(webpage):
    names = re.findall(
        r'<div class="model__name">(.*?)</div>', webpage, re.S | re.I)
    if names:
        return _split_list([_clean_text(name) for name in names])

    for class_name in (
        "video-info-item--full-chanel",
        "video-info-item--publisher",
        "video-info-item--channel",
    ):
        for match in re.finditer(
                rf'class="[^"]*{re.escape(class_name)}[^"]*"', webpage, re.I):
            window = webpage[match.end():match.end() + 1500]
            value = re.search(
                r'class="video-info-item__value"[^>]*>(.*?)</span>', window, re.S)
            if value:
                names = _split_list(value.group(1))
                if names:
                    return names

    for block in re.findall(
            r'<li[^>]*class="[^"]*item-info__item[^"]*"[^>]*>(.*?)</li>',
            webpage,
            re.S | re.I,
    ):
        if not re.search(r"(?:ico-?star2?|ico-star)", block, re.I):
            continue
        values = [
            _clean_text(value)
            for value in re.findall(
                r'class="item-info__text"[^>]*>(.*?)</div>', block, re.S)
        ]
        values = [value for value in values if value]
        if values:
            if len(values) > 1:
                return values
            return _split_list(values[0])
    return []


def _scene_tags(webpage):
    tags = []
    seen = set()
    for match in re.finditer(
            r'<a[^>]*class="[^"]*tags__item[^"]*"[^>]*>(.*?)</a>',
            webpage,
            re.S | re.I,
    ):
        name = _clean_text(match.group(1))
        if not name or name.casefold() == "see all...":
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        tags.append(name)
    return tags


def _scene_formats(webpage, page_url):
    formats = []
    seen = set()

    player = re.search(
        r'id="player-rmp"(.*?)(?:</div>|<div id="trailer-postroll")',
        webpage,
        re.S | re.I,
    )
    scope = player.group(1) if player else ""

    for tag in re.findall(r"<source\b[^>]*>", scope, re.I | re.S):
        src = _attr(tag, "src")
        if not src:
            continue
        format_url = _absolute_url(page_url, src)
        if not format_url or format_url in seen:
            continue
        ext = determine_ext(format_url)
        if ext not in ("mp4", "webm", "m3u8"):
            continue
        seen.add(format_url)
        label = _clean_text(_attr(tag, "title"))
        resolution = parse_resolution(label) or parse_resolution(format_url)
        height = resolution.get("height")
        fmt = {
            "url": format_url,
            "format_id": label or (f"{height}p" if height else "trailer"),
            "ext": ext,
            "http_headers": {"Referer": page_url},
        }
        if height:
            fmt["height"] = height
        formats.append(fmt)

    if formats:
        return formats

    # Compact player-item template: the free sample is a short preview clip.
    start = webpage.find("player-item__block")
    end = webpage.find("player-item__description", start + 1) if start >= 0 else -1
    if start >= 0 and end > start:
        for tag in re.findall(
                r"<source\b[^>]*>", webpage[start:end], re.I | re.S):
            src = _attr(tag, "src") or _attr(tag, "data-src")
            if not src or "preview" not in src.casefold():
                continue
            format_url = _absolute_url(page_url, src)
            if not format_url:
                continue
            formats.append({
                "url": format_url,
                "format_id": "preview",
                "ext": determine_ext(format_url) or "mp4",
                "format_note": "preview",
                "http_headers": {"Referer": page_url},
            })
            break
    return formats


def _metadata_from_search(search_html, video_id):
    for block in re.findall(
            r'<li class="grid__item">(.*?)</li>',
            search_html,
            re.S | re.I,
    ):
        if f"/videos/{video_id}" not in block:
            continue
        metadata = {}
        duration = re.search(
            r'class="item__time"[^>]*>(.*?)</div>', block, re.S)
        if duration:
            metadata["duration"] = _parse_duration(duration.group(1))
        date = re.search(r'class="item__date"[^>]*>(.*?)</div>', block, re.S)
        if date:
            metadata["upload_date"] = _upload_date(date.group(1))
        return {key: value for key, value in metadata.items() if value}
    return {}


def _studio_name(webpage, page_url):
    match = re.search(
        r'class="[^"]*player-additional__site[^"]*"[^>]*>(.*?)</a>',
        webpage,
        re.S | re.I,
    )
    if match:
        name = _clean_text(match.group(1))
        if name:
            key = re.sub(r"[^a-z0-9]", "", name.casefold())
            for site_name in SITE_NAMES.values():
                if key == re.sub(r"[^a-z0-9]", "", site_name.casefold()):
                    return site_name
            return name
    host = urllib.parse.urlparse(page_url).hostname or ""
    if host.startswith("www."):
        host = host[4:]
    return SITE_NAMES.get(host)


class Vip4kIE(InfoExtractor):
    IE_NAME = "vip4k"
    _VALID_URL = (
        rf"https?://(?:www\.)?(?:{_HOSTS})/"
        rf"(?:[a-z]{{2}}/)?videos/(?P<id>\d+)/?(?:[?#].*)?$"
    )
    _TESTS = [
        {
            "url": "https://vip4k.com/en/videos/1469",
            "info_dict": {
                "id": "1469",
                "title": "Dreams cum true",
                "ext": "mp4",
                "upload_date": "20261119",
                "age_limit": 18,
                "uploader": "Pie4K",
                "cast": ["Kitty Wild", "Karman"],
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://black4k.com/en/videos/10",
            "only_matching": True,
        },
        {
            "url": "https://bufu.xxx/en/videos/1212",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(
            url,
            video_id,
            note="Downloading scene page",
            headers={"User-Agent": USER_AGENT},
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

        thumbnail = _scene_image(webpage, page_url)
        if thumbnail:
            info["thumbnail"] = thumbnail
        duration = _scene_duration(webpage)
        upload_date = _scene_date(webpage)
        if not duration or not upload_date:
            host = urllib.parse.urlparse(page_url).netloc or "vip4k.com"
            search_url = (
                f"https://{host}/en/search/"
                f"{urllib.parse.quote(title, safe='')}"
            )
            try:
                search_html = self._download_webpage(
                    search_url,
                    video_id,
                    note="Downloading search page for metadata",
                    headers={"User-Agent": USER_AGENT},
                )
                metadata = _metadata_from_search(search_html, video_id)
            except ExtractorError:
                metadata = {}
            duration = duration or metadata.get("duration")
            upload_date = upload_date or metadata.get("upload_date")
        if duration:
            info["duration"] = duration
        if upload_date:
            info["upload_date"] = upload_date
        details = _scene_details(webpage)
        if details:
            info["description"] = details
        uploader = _studio_name(webpage, page_url)
        cast = _scene_models(webpage)
        if uploader:
            bad_names = {
                re.sub(r"[^a-z0-9]", "", name.casefold())
                for name in list(SITE_NAMES.values()) + [uploader]
            }
            cast = [
                name for name in cast
                if re.sub(r"[^a-z0-9]", "", name.casefold()) not in bad_names
            ]
        if cast:
            info["cast"] = cast
        tags = _scene_tags(webpage)
        if tags:
            info["tags"] = tags
        if uploader:
            info["uploader"] = uploader
        return info

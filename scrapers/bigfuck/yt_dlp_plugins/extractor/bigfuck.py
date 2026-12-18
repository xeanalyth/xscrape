"""yt-dlp extractor plugin for bigfuck.tv.

BigFuck renders scene pages with Astro.  Metadata comes from schema.org
JSON-LD and the signed HLS/MP4 media URLs live in the ``GalleryPlayer``
Astro island props (``gallery.urls``).  Embed pages carry the same island and
canonical link.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/bigfuck
    ln -s "$PWD/yt_dlp_plugins" \
        ~/.config/yt-dlp/plugins/bigfuck/yt_dlp_plugins
"""

from __future__ import annotations

import datetime
import html
import json
import re
from typing import Any, Dict, List, Optional

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext

__all__ = ["BigFuckIE"]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
_BASE = "https://bigfuck.tv"
_BRAND_RE = re.compile(
    r"\s*[—–-]\s*Free Porn Video\s*\|\s*BigFuck\.TV\s*$", re.I)
_GENERIC_DESCRIPTION_RE = re.compile(
    r"(?i)^watch\s.+?\s+on\s+bigfuck\.tv\s+and\s+check\s+out\s+more\s+"
    r"related\s+free\s+sex\s+videos")


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", html.unescape(str(value or ""))).strip()


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag or "", re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _parse_duration(value: Any) -> Optional[int]:
    if isinstance(value, (int, float)):
        return int(value) or None
    text = _clean_text(value)
    if not text:
        return None
    if re.fullmatch(r"\d+", text):
        return int(text) or None
    iso = re.fullmatch(
        r"P(?:(\d+(?:\.\d+)?)D)?"
        r"(?:T(?:(\d+(?:\.\d+)?)H)?(?:(\d+(?:\.\d+)?)M)?"
        r"(?:(\d+(?:\.\d+)?)S)?)?",
        text, re.I)
    if iso and any(iso.groups()):
        days, hours, minutes, seconds = (
            float(part or 0) for part in iso.groups())
        return int(days * 86400 + hours * 3600 + minutes * 60 + seconds) or None
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total or None
    return None


def _upload_date(value: Any) -> Optional[str]:
    match = re.search(r"(\d{4})-(\d{2})-(\d{2})", str(value or ""))
    if not match:
        return None
    year, month, day = (int(part) for part in match.groups())
    try:
        return datetime.date(year, month, day).strftime("%Y%m%d")
    except ValueError:
        return None


def _canonical_url(markup: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", markup or "", re.I):
        rel = (_attr(tag, "rel") or "").casefold()
        if "canonical" in rel.split():
            href = _attr(tag, "href")
            if href:
                return href
    return fallback


def _json_ld_nodes(markup: str) -> List[Dict[str, Any]]:
    nodes: List[Dict[str, Any]] = []
    for match in re.finditer(
        r'<script\b[^>]*\btype\s*=\s*'
        r'(?:["\']application/ld\+json["\']|application/ld\+json)[^>]*>'
        r"(.*?)</script>",
        markup or "",
        re.S | re.I,
    ):
        try:
            data = json.loads(html.unescape(match.group(1)).strip())
        except (TypeError, ValueError):
            continue
        stack = [data]
        while stack:
            node = stack.pop(0)
            if isinstance(node, list):
                stack.extend(node)
                continue
            if not isinstance(node, dict):
                continue
            nodes.append(node)
            stack.extend(node.values())
    return nodes


def _type_values(node: Dict[str, Any]) -> List[str]:
    value = node.get("@type")
    if isinstance(value, list):
        return [str(item).casefold() for item in value]
    return [str(value or "").casefold()]


def _find_video_object(markup: str) -> Dict[str, Any]:
    for node in _json_ld_nodes(markup):
        if "videoobject" in _type_values(node):
            return node
    return {}


def _person_map(markup: str) -> Dict[str, Dict[str, Any]]:
    people = {}
    for node in _json_ld_nodes(markup):
        if "person" not in _type_values(node):
            continue
        name = _clean_text(node.get("name"))
        identifier = _clean_text(node.get("@id"))
        if name and identifier:
            people[identifier] = node
    return people


def _unwrap_astro(value: Any) -> Any:
    if isinstance(value, list):
        if len(value) == 2 and value[0] in (0, 1):
            return _unwrap_astro(value[1])
        return [_unwrap_astro(item) for item in value]
    if isinstance(value, dict):
        return {key: _unwrap_astro(item) for key, item in value.items()}
    return value


def _astro_gallery(markup: str) -> Dict[str, Any]:
    for match in re.finditer(r"<astro-island\b([^>]*)>", markup or "",
                             re.S | re.I):
        attrs = match.group(1)
        component = _attr(attrs, "component-url") or ""
        raw_props = _attr(attrs, "props")
        if not raw_props:
            continue
        if "galleryplayer" not in component.casefold() and \
                '"gallery"' not in raw_props[:200]:
            continue
        try:
            data = json.loads(raw_props)
        except (TypeError, ValueError):
            continue
        data = _unwrap_astro(data)
        if isinstance(data, dict) and isinstance(data.get("gallery"), dict):
            return data["gallery"]
    return {}


def _formats(gallery: Dict[str, Any], page_url: str) -> List[Dict[str, Any]]:
    urls = gallery.get("urls")
    if not isinstance(urls, dict):
        return []
    formats: List[Dict[str, Any]] = []
    seen = set()
    headers = {"User-Agent": _USER_AGENT, "Referer": page_url}

    raw_mp4 = urls.get("mp4") or []
    if isinstance(raw_mp4, str):
        raw_mp4 = [raw_mp4]
    for index, url in enumerate(raw_mp4):
        if not isinstance(url, str) or not url.strip():
            continue
        if url in seen:
            continue
        seen.add(url)
        fmt = {
            "url": url,
            "ext": determine_ext(url) or "mp4",
            "format_id": "mp4" if len(raw_mp4) == 1 else f"mp4-{index + 1}",
            "http_headers": headers,
        }
        formats.append(fmt)

    hls = urls.get("hls")
    if isinstance(hls, str) and hls.strip() and hls not in seen:
        formats.append({
            "url": hls,
            "ext": "mp4",
            "format_id": "hls",
            "protocol": "m3u8_native",
            "preference": -1,
            "http_headers": headers,
        })
    return formats


class BigFuckIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?bigfuck\.tv/"
        r"(?:video|embed)/(?P<id>\d+)(?:/(?P<slug>[^/?#]+))?/?"
        r"(?:[?#].*)?$"
    )
    _TESTS = [
        {
            "url": (
                "https://bigfuck.tv/video/352600/"
                "punishgals-fetish-hard-ramming-in-company-with-sydney-cole/"
            ),
            "info_dict": {
                "id": "352600",
                "title": (
                    "PunishGals - Fetish hard ramming in company with "
                    "Sydney Cole"
                ),
                "ext": "mp4",
                "duration": 480,
                "upload_date": "20180706",
                "age_limit": 18,
                "cast": ["Sydney Cole"],
                "channel": "TeamSkeet",
            },
            "params": {"skip_download": True},
        },
        {
            "url": (
                "https://bigfuck.tv/embed/352600/"
                "punishgals-fetish-hard-ramming-in-company-with-sydney-cole"
            ),
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group("id")
        webpage = self._download_webpage(
            url,
            video_id,
            headers={"User-Agent": _USER_AGENT, "Referer": f"{_BASE}/"},
        )
        canonical = _canonical_url(webpage, url)
        video = _find_video_object(webpage)
        gallery = _astro_gallery(webpage)

        title = (
            _clean_text(video.get("name"))
            or _clean_text(gallery.get("title"))
            or _clean_text(self._og_search_title(webpage, default=None))
            or _clean_text(self._html_extract_title(webpage, default=None))
        )
        title = _BRAND_RE.sub("", title).strip()
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        duration = _parse_duration(video.get("duration"))
        if not duration:
            duration = _parse_duration(gallery.get("duration"))
        if not duration:
            duration = _parse_duration(
                self._html_search_meta(
                    ("video:duration", "og:video:duration"),
                    webpage, default=None))

        upload_date = _upload_date(video.get("uploadDate"))
        thumbnail = video.get("thumbnailUrl") or gallery.get("posterUrl")
        if not thumbnail:
            thumbnail = self._og_search_thumbnail(webpage, default=None)
        if not thumbnail:
            thumbnail = self._html_search_meta(
                "twitter:image", webpage, default=None)

        description = _clean_text(video.get("description"))
        if not description or _GENERIC_DESCRIPTION_RE.match(description):
            description = None

        formats = _formats(gallery, web_url := canonical or url)
        if not formats:
            raise ExtractorError(
                "No downloadable video files found in player props",
                expected=True)

        people = _person_map(webpage)
        actors = video.get("actor") or []
        if isinstance(actors, dict):
            actors = [actors]
        cast = []
        for actor in actors:
            if not isinstance(actor, dict):
                continue
            identifier = _clean_text(actor.get("@id"))
            node = people.get(identifier, {})
            name = _clean_text(node.get("name") or actor.get("name"))
            if name and name not in cast:
                cast.append(name)

        genre = video.get("genre")
        if isinstance(genre, str):
            genre = [part.strip() for part in genre.split(",")]
        categories = [
            _clean_text(item) for item in (genre or [])
            if _clean_text(item)
        ]
        keywords = video.get("keywords")
        if isinstance(keywords, list):
            keywords = ", ".join(str(item) for item in keywords)
        tags = [
            _clean_text(part) for part in str(keywords or "").split(",")
            if _clean_text(part)
        ]

        channel = None
        channel_url = None
        author = video.get("author")
        if isinstance(author, list):
            author = author[0] if author else None
        if isinstance(author, dict):
            channel = _clean_text(author.get("name"))
            if channel and channel.casefold() in {"bigfuck.tv", "bigfuck"}:
                channel = None
            channel_url = _clean_text(author.get("url")) or None

        info = {
            "id": video_id,
            "display_id": mobj.group("slug") or video_id,
            "title": title,
            "formats": formats,
            "webpage_url": web_url,
            "age_limit": 18,
        }
        if mobj.group("slug"):
            info["display_id"] = mobj.group("slug")
        if duration:
            info["duration"] = duration
        if upload_date:
            info["upload_date"] = upload_date
        if thumbnail:
            info["thumbnail"] = thumbnail
        if description:
            info["description"] = description
        if cast:
            info["cast"] = cast
        if categories:
            info["categories"] = categories
        if tags:
            info["tags"] = tags
        if channel:
            info["channel"] = channel
            info["uploader"] = channel
        if channel_url:
            info["channel_url"] = channel_url
        return info

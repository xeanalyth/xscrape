"""yt-dlp extractor plugin for burningangel.com.

Burning Angel is a Gamma/Adult Time freetour. Scene metadata (including the
public trailer URLs) lives in the network's Algolia ``all_scenes`` index. The
page embeds the current search key in ``window.env``.

The full scene is members-only, so this extractor exposes the free public
trailer qualities and labels them accordingly.
"""

from __future__ import annotations

import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    parse_duration,
    parse_resolution,
    url_or_none,
)

__all__ = ["BurningAngelIE"]

IMAGE_CDN = "https://images03-fame.gammacdn.com"
_ENV_RE = re.compile(r"window\.env\s*=\s*(\{.*?\});", re.S)
_BR_RE = re.compile(r"<\s*/?\s*br\s*/?\s*>", re.I)


def _extract_auth(webpage):
    match = _ENV_RE.search(webpage)
    if match:
        try:
            env = json.loads(match.group(1))
        except ValueError:
            env = {}
        algolia = ((env.get("api") or {}).get("algolia") or {})
        if algolia.get("applicationID") and algolia.get("apiKey"):
            return str(algolia["applicationID"]), str(algolia["apiKey"])
    direct = re.search(
        r'appId\s*:\s*["\']([^"\']+)["\'][^}]*?apiKey\s*:\s*["\']([^"\']+)["\']',
        webpage,
    )
    if direct:
        return direct.group(1), direct.group(2)
    raise ExtractorError(
        "Could not find Algolia credentials on the page", expected=True)


def _clean(value):
    text = _BR_RE.sub("\n", str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _scene_image(hit):
    pictures = hit.get("pictures")
    if not isinstance(pictures, dict):
        return None
    best = None
    for group in ("nsfw", "sfw"):
        top = ((pictures.get(group) or {}).get("top") or {})
        if isinstance(top, dict):
            for value in top.values():
                if value:
                    best = str(value)
    if not best:
        for key in ("1920x1080", "1280x720", "960x544", "485x270"):
            if pictures.get(key):
                best = str(pictures[key])
                break
    if not best:
        return None
    return f"{IMAGE_CDN}/movies{best}" if best.startswith("/") else best


def _trailer_formats(hit):
    trailers = hit.get("trailers")
    formats = []
    seen = set()
    if isinstance(trailers, dict):
        for label, format_url in trailers.items():
            if not format_url or format_url in seen:
                continue
            seen.add(format_url)
            fmt = {
                "url": format_url,
                "format_id": f"trailer-{label}",
                "ext": "mp4",
                "format_note": "Free public trailer",
            }
            resolution = parse_resolution(str(label))
            if resolution:
                fmt.update(resolution)
            formats.append(fmt)
    for item in hit.get("video_formats") or []:
        if not isinstance(item, dict):
            continue
        format_url = item.get("trailer_url")
        if not format_url or format_url in seen:
            continue
        seen.add(format_url)
        label = str(item.get("format") or "trailer")
        fmt = {
            "url": format_url,
            "format_id": f"trailer-{label}",
            "ext": "mp4",
            "format_note": "Free public trailer",
        }
        resolution = parse_resolution(label)
        if resolution:
            fmt.update(resolution)
        formats.append(fmt)
    return formats


class BurningAngelIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?burningangel\.com/(?:[a-z]{2}/)?"
        r"video/(?:[^/?#]+/)*(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.burningangel.com/en/video/burningangel/"
                "Shadowbanned-Part-3/197448"
            ),
            "info_dict": {
                "id": "197448",
                "title": "Shadowbanned: Part 3",
                "ext": "mp4",
                "upload_date": "20211114",
                "duration": 1932,
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://www.burningangel.com/en/video/197448",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        clip_id = self._match_id(url)
        webpage = self._download_webpage(url, clip_id)
        app_id, api_key = _extract_auth(webpage)

        response = self._download_json(
            f"https://{app_id}-dsn.algolia.net/1/indexes/all_scenes/query",
            clip_id, note="Downloading scene metadata",
            data=json.dumps({
                "query": "",
                "filters": f"clip_id:{clip_id}",
                "hitsPerPage": 1,
                "attributesToHighlight": [],
            }).encode(),
            headers={
                "Content-Type": "application/json",
                "X-Algolia-Application-Id": app_id,
                "X-Algolia-API-Key": api_key,
                "Referer": "https://www.burningangel.com/",
                "Origin": "https://www.burningangel.com",
            },
        )
        hits = response.get("hits") if isinstance(response, dict) else None
        hit = hits[0] if hits else None
        if not isinstance(hit, dict):
            raise ExtractorError(
                f"Scene {clip_id} was not found in the search index",
                expected=True)

        formats = _trailer_formats(hit)
        if not formats:
            raise ExtractorError(
                "No free public trailer found for this scene", expected=True)

        title = _clean(hit.get("title")) or f"Burning Angel {clip_id}"
        description = _clean(hit.get("description")) or None
        if description and description.casefold() == title.casefold():
            description = None

        upload_date = None
        date_match = re.match(
            r"(\d{4})-(\d{2})-(\d{2})", str(hit.get("release_date") or ""))
        if date_match:
            upload_date = "".join(date_match.groups())

        cast = []
        for actor in hit.get("actors") or []:
            if isinstance(actor, dict):
                name = _clean(actor.get("name"))
                if name and name not in cast:
                    cast.append(name)

        tags = []
        for item in hit.get("categories") or []:
            if isinstance(item, dict):
                name = _clean(item.get("name"))
            else:
                name = _clean(item)
            if name and name not in tags:
                tags.append(name)
        for value in hit.get("content_tags") or []:
            name = _clean(value)
            if name and name not in tags:
                tags.append(name)

        duration = hit.get("length")
        if not isinstance(duration, int):
            duration = parse_duration(hit.get("clip_length"))

        studio = _clean(
            hit.get("studio_name")
            or (hit.get("mainChannel") or {}).get("name")
            or hit.get("sitename_pretty"))

        return {
            "id": clip_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
            "thumbnail": url_or_none(_scene_image(hit)),
            "description": description,
            "duration": duration,
            "upload_date": upload_date,
            "cast": cast or None,
            "tags": tags or None,
            "uploader": studio or "Burning Angel",
        }
